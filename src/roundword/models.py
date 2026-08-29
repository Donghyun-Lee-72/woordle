"""Typed domain models shared by the Worker and Durable Object."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Literal

from .realtime import TicketRecord

Language = Literal["ko", "en"]
RoomPhase = Literal["lobby", "playing", "finished"]
TileState = Literal["correct", "present", "absent"]


@dataclass(slots=True)
class RoomConfig:
    """Immutable settings selected when a room is created."""

    language: Language
    player_limit: int
    token_length: int
    attempts: int = 5

    def to_client(self) -> dict[str, object]:
        """Return the camelCase representation consumed by the browser."""
        return {
            "language": self.language,
            "playerLimit": self.player_limit,
            "tokenLength": self.token_length,
            "attempts": self.attempts,
        }

    @classmethod
    def from_dict(cls, value: dict[str, object]) -> RoomConfig:
        """Build settings from an internal RPC payload."""
        return cls(
            language="en" if value.get("language") == "en" else "ko",
            player_limit=int(value["playerLimit"]),
            token_length=int(value["tokenLength"]),
            attempts=int(value.get("attempts", 5)),
        )


@dataclass(slots=True)
class Guess:
    """One validated guess and the server-computed marks."""

    word: str
    tokens: list[str]
    states: list[TileState]

    def to_client(self) -> dict[str, object]:
        """Serialize a guess without exposing another player's data."""
        return asdict(self)


@dataclass(slots=True)
class PartySeat:
    """An ephemeral seat that exists only for the current room party."""

    seat_id: str
    name: str
    token_hash: str
    word: str | None = None
    tokens: list[str] | None = None
    answer_seat_id: str | None = None
    guesses: list[Guess] = field(default_factory=list)
    finished: bool = False
    solved: bool = False
    last_elapsed_ms: int | None = None
    finish_elapsed_ms: int | None = None

    def to_storage(self) -> dict[str, object]:
        """Serialize private seat state for Durable Object storage."""
        return {
            "seat_id": self.seat_id,
            "name": self.name,
            "token_hash": self.token_hash,
            "word": self.word,
            "tokens": self.tokens,
            "answer_seat_id": self.answer_seat_id,
            "guesses": [asdict(guess) for guess in self.guesses],
            "finished": self.finished,
            "solved": self.solved,
            "last_elapsed_ms": self.last_elapsed_ms,
            "finish_elapsed_ms": self.finish_elapsed_ms,
        }

    @classmethod
    def from_storage(cls, value: dict[str, object]) -> PartySeat:
        """Restore a seat after a Durable Object wake-up."""
        raw_guesses = value.get("guesses", [])
        return cls(
            seat_id=str(value["seat_id"]),
            name=str(value["name"]),
            token_hash=str(value["token_hash"]),
            word=value.get("word") if isinstance(value.get("word"), str) else None,
            tokens=list(value["tokens"]) if value.get("tokens") else None,
            answer_seat_id=(str(value["answer_seat_id"]) if value.get("answer_seat_id") else None),
            guesses=[Guess(**guess) for guess in raw_guesses],
            finished=bool(value.get("finished", False)),
            solved=bool(value.get("solved", False)),
            last_elapsed_ms=(
                int(value["last_elapsed_ms"]) if value.get("last_elapsed_ms") is not None else None
            ),
            finish_elapsed_ms=(
                int(value["finish_elapsed_ms"])
                if value.get("finish_elapsed_ms") is not None
                else None
            ),
        )


@dataclass(slots=True)
class RoomState:
    """Server-authoritative state for one four-digit room code."""

    code: str
    phase: RoomPhase
    config: RoomConfig
    seats: list[PartySeat]
    created_at: int
    round_id: str | None = None
    tickets: list[TicketRecord] = field(default_factory=list)
    last_activity_at: int | None = None

    def to_storage(self) -> dict[str, object]:
        """Serialize the complete recoverable room state."""
        return {
            "code": self.code,
            "phase": self.phase,
            "config": self.config.to_client(),
            "seats": [seat.to_storage() for seat in self.seats],
            "round_id": self.round_id,
            "created_at": self.created_at,
            "tickets": [ticket.to_storage() for ticket in self.tickets],
            "last_activity_at": self.last_activity_at
            if self.last_activity_at is not None
            else self.created_at,
        }

    @classmethod
    def from_storage(cls, value: dict[str, object]) -> RoomState:
        """Restore room state from Durable Object storage."""
        return cls(
            code=str(value["code"]),
            phase=value["phase"],
            config=RoomConfig.from_dict(value["config"]),
            seats=[PartySeat.from_storage(seat) for seat in value["seats"]],
            round_id=str(value["round_id"]) if value.get("round_id") else None,
            created_at=int(value["created_at"]),
            tickets=[TicketRecord.from_storage(ticket) for ticket in value.get("tickets", [])],
            # Pre-expiry rooms had no activity value, so creation is the safe fallback.
            last_activity_at=(
                int(value["last_activity_at"])
                if value.get("last_activity_at") is not None
                else int(value["created_at"])
            ),
        )


def backfill_playing_round_id(room: RoomState, round_id: str) -> bool:
    """Set a stable ID only for a legacy playing room that lacks one."""
    if room.phase != "playing" or room.round_id is not None:
        return False
    room.round_id = round_id
    return True
