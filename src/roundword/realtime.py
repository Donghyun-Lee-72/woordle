"""Small, testable pieces of the room WebSocket protocol."""

from __future__ import annotations

import hashlib
import json
import secrets
from dataclasses import dataclass

TICKET_TTL_MS = 30_000
SOCKET_PROTOCOL_PREFIX = "roundword.v1."


def client_frame_reply(message: object) -> str | None:
    """Return the only supported client-frame reply without changing room state."""
    try:
        frame = json.loads(str(message))
    except (TypeError, json.JSONDecodeError):
        return None
    if frame == {"type": "ping"}:
        return '{"type":"pong","v":1}'
    return None


def close_reply(code: object, reason: object) -> tuple[int, str]:
    """Normalize a peer close frame to arguments safe for ``WebSocket.close``.

    The WebSocket API rejects reserved and out-of-range close codes.  A peer
    that did not send a usable code is acknowledged as a normal closure.
    """
    valid_code = (
        isinstance(code, int)
        and not isinstance(code, bool)
        and ((1000 <= code <= 1014 and code not in {1004, 1005, 1006}) or 3000 <= code <= 4999)
    )
    safe_code = code if valid_code else 1000
    encoded_reason = str(reason) if isinstance(reason, str) else ""
    encoded = encoded_reason.encode("utf-8")[:123]
    while True:
        try:
            return safe_code, encoded.decode("utf-8")
        except UnicodeDecodeError as error:
            encoded = encoded[: error.start]


@dataclass(slots=True)
class TicketRecord:
    """The only ticket data persisted in Durable Object storage."""

    token_hash: str
    party_seat_id: str
    expires_at: int

    def to_storage(self) -> dict[str, object]:
        return {
            "token_hash": self.token_hash,
            "party_seat_id": self.party_seat_id,
            "expires_at": self.expires_at,
        }

    @classmethod
    def from_storage(cls, value: dict[str, object]) -> TicketRecord:
        return cls(
            token_hash=str(value["token_hash"]),
            party_seat_id=str(value["party_seat_id"]),
            expires_at=int(value["expires_at"]),
        )


def ticket_hash(ticket: str) -> str:
    return hashlib.sha256(ticket.encode()).hexdigest()


def socket_protocol(ticket: str) -> str:
    """Build the one protocol token sent by the browser during the upgrade."""
    return f"{SOCKET_PROTOCOL_PREFIX}{ticket}"


def parse_socket_protocol(value: object) -> str | None:
    """Accept exactly one versioned protocol token; reject header lists and malformed tickets."""
    if not isinstance(value, str) or "," in value or not value.startswith(SOCKET_PROTOCOL_PREFIX):
        return None
    ticket = value.removeprefix(SOCKET_PROTOCOL_PREFIX)
    if ticket and all(char.isascii() and (char.isalnum() or char in "-_") for char in ticket):
        return ticket
    return None


def purge_expired(tickets: list[TicketRecord], now_ms: int) -> list[TicketRecord]:
    """Keep tickets valid at their exact expiry instant, and discard older ones."""
    return [ticket for ticket in tickets if ticket.expires_at >= now_ms]


def issue_ticket(
    tickets: list[TicketRecord], party_seat_id: str, now_ms: int
) -> tuple[str, list[TicketRecord]]:
    ticket = secrets.token_urlsafe(32)
    record = TicketRecord(ticket_hash(ticket), party_seat_id, now_ms + TICKET_TTL_MS)
    return ticket, [*purge_expired(tickets, now_ms), record]


def consume_ticket(
    tickets: list[TicketRecord], ticket: str, now_ms: int
) -> tuple[str | None, list[TicketRecord]]:
    """Consume a ticket once, returning its seat and the remaining records."""
    wanted = ticket_hash(ticket)
    seat_id: str | None = None
    remaining: list[TicketRecord] = []
    for record in tickets:
        if record.expires_at < now_ms:
            continue
        if record.token_hash == wanted and seat_id is None:
            seat_id = record.party_seat_id
            continue
        remaining.append(record)
    return seat_id, remaining


def snapshot_frame(room: dict[str, object]) -> str:
    """Create the versioned server-to-client frame."""
    return json.dumps({"type": "room_snapshot", "v": 1, "room": room}, ensure_ascii=False)
