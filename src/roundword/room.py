"""Durable Object state machine for one RoundWord room."""

from __future__ import annotations

import hashlib
import json
import time
import uuid

from js import WebSocketPair
from pyodide.ffi import to_js
from workers import DurableObject, Response

from .assignment import random_derangement
from .expiry import expiry_at, expiry_policy_from_overrides, is_expired, should_schedule_alarm
from .models import Guess, PartySeat, RoomConfig, RoomState, backfill_playing_round_id
from .realtime import (
    client_frame_reply,
    close_reply,
    consume_ticket,
    issue_ticket,
    parse_socket_protocol,
    snapshot_frame,
)
from .scoring import is_solved, score_tokens
from .timing import validate_elapsed_ms
from .views import public_room_view


def _token_hash(token: str) -> str:
    """Hash a resume token before it enters Durable Object storage."""
    return hashlib.sha256(token.encode()).hexdigest()


class Room(DurableObject):
    """The single serialized authority for a room code.

    Public RPC methods return JSON strings so the boundary between Python and
    the Workers runtime remains explicit and easy to inspect. Secret answers,
    full assignments, and other seats' guesses appear only after the round ends.
    """

    async def _load(self) -> RoomState | None:
        raw = await self.ctx.storage.get("room")
        if not raw:
            return None
        value = json.loads(raw)
        room = RoomState.from_storage(value)
        if is_expired(
            room.created_at,
            self._last_activity(room),
            room.phase,
            self._now_ms(),
            self._expiry_policy(),
        ):
            await self._expire(room)
            return None
        needs_backfill = "last_activity_at" not in value
        # A pre-timing playing room needs a stable round identity before any view
        # is returned. This storage repair deliberately leaves last_activity_at alone.
        if backfill_playing_round_id(room, uuid.uuid4().hex):
            needs_backfill = True
        # Persist compatibility defaults without counting the repair as activity.
        if needs_backfill:
            await self._save(room)
        return room

    async def _load_stored(self) -> RoomState | None:
        raw = await self.ctx.storage.get("room")
        return RoomState.from_storage(json.loads(raw)) if raw else None

    async def _save(self, room: RoomState) -> None:
        await self.ctx.storage.put("room", json.dumps(room.to_storage(), ensure_ascii=False))
        await self._schedule_alarm(room)

    @staticmethod
    def _now_ms() -> int:
        return int(time.time() * 1000)

    def _expiry_policy(self):
        """Explicit local-only vars permit a fast alarm integration spike."""
        return expiry_policy_from_overrides(
            {
                "ROOM_IDLE_TTL_MS": getattr(self.env, "ROOM_IDLE_TTL_MS", None),
                "ROOM_FINISHED_TTL_MS": getattr(self.env, "ROOM_FINISHED_TTL_MS", None),
                "ROOM_HARD_LIFETIME_MS": getattr(self.env, "ROOM_HARD_LIFETIME_MS", None),
            }
        )

    @staticmethod
    def _last_activity(room: RoomState) -> int:
        return room.last_activity_at if room.last_activity_at is not None else room.created_at

    async def _schedule_alarm(self, room: RoomState) -> None:
        """Avoid an alarm write unless the calculated deadline changed."""
        target = expiry_at(
            room.created_at, self._last_activity(room), room.phase, self._expiry_policy()
        )
        if should_schedule_alarm(await self.ctx.storage.getAlarm(), target):
            await self.ctx.storage.setAlarm(target)

    async def alarm(self) -> None:
        """Delete expired rooms; a prematurely delivered alarm is harmlessly restored."""
        room = await self._load_stored()
        if not room:
            return
        if not is_expired(
            room.created_at,
            self._last_activity(room),
            room.phase,
            self._now_ms(),
            self._expiry_policy(),
        ):
            await self._schedule_alarm(room)
            return
        await self._expire(room)

    async def _expire(self, room: RoomState) -> None:
        """Notify connected players before irreversibly deleting room storage."""
        for socket in self.ctx.getWebSockets():
            try:
                socket.close(4001, "ROOM_EXPIRED")
            except Exception:
                continue
        await self.ctx.storage.deleteAlarm()
        await self.ctx.storage.deleteAll()

    async def _broadcast(self, room: RoomState) -> None:
        """Send each hibernating socket only its own filtered snapshot."""
        for socket in self.ctx.getWebSockets():
            try:
                seat_id = socket.deserializeAttachment()
                seat = next((item for item in room.seats if item.seat_id == seat_id), None)
                if seat:
                    socket.send(snapshot_frame(self._public_view(room, seat)))
            except Exception:
                # A closed socket can race with a state change; its close callback cleans it up.
                continue

    async def issue_socket_ticket(self, token: str) -> str:
        room = await self._load()
        if not room:
            return self._result(
                {"error": "만료되었거나 존재하지 않는 방이에요.", "code": "ROOM_NOT_FOUND"}, 404
            )
        seat = self._authenticate(room, token)
        if not seat:
            return self._result({"error": "세션이 유효하지 않아요.", "code": "UNAUTHORIZED"}, 401)
        ticket, room.tickets = issue_ticket(room.tickets, seat.seat_id, self._now_ms())
        await self._save(room)
        return self._result({"ticket": ticket, "expiresInMs": 30_000})

    async def fetch(self, request):
        """Consume a one-use ticket and hand the client half of a WebSocketPair back."""
        selected_protocol = request.headers.get("sec-websocket-protocol") or ""
        ticket = parse_socket_protocol(selected_protocol)
        room = await self._load()
        if not room:
            return Response(
                json.dumps(
                    {"error": "만료되었거나 존재하지 않는 방이에요.", "code": "ROOM_NOT_FOUND"}
                ),
                status=404,
                headers={"content-type": "application/json; charset=utf-8"},
            )
        if ticket is None:
            return Response("Unauthorized", status=401)
        seat_id, room.tickets = consume_ticket(room.tickets, ticket, self._now_ms())
        await self._save(room)
        seat = next((item for item in room.seats if item.seat_id == seat_id), None)
        if not seat:
            return Response("Unauthorized", status=401)

        client, server = WebSocketPair.new().object_values()
        server.serializeAttachment(seat_id)
        # DurableObjectState requires a real JavaScript Array, not a Python list.
        tags = to_js([seat_id])
        self.ctx.acceptWebSocket(server, tags)
        server.send(snapshot_frame(self._public_view(room, seat)))
        return Response(
            None,
            status=101,
            headers={"sec-websocket-protocol": selected_protocol},
            web_socket=client,
        )

    async def webSocketMessage(self, socket, message) -> None:
        if reply := client_frame_reply(message):
            socket.send(reply)

    async def webSocketClose(self, socket, code, reason, _was_clean) -> None:
        """Complete the Hibernation close handshake on all compatibility dates."""
        safe_code, safe_reason = close_reply(code, reason)
        socket.close(safe_code, safe_reason)

    async def webSocketError(self, socket, _error) -> None:
        return None

    @staticmethod
    def _result(payload: object, status: int = 200) -> str:
        return json.dumps({"status": status, "payload": payload}, ensure_ascii=False)

    @staticmethod
    def _authenticate(room: RoomState, token: str) -> PartySeat | None:
        digest = _token_hash(token)
        return next((seat for seat in room.seats if seat.token_hash == digest), None)

    @staticmethod
    def _public_view(room: RoomState, self_seat: PartySeat) -> dict[str, object]:
        return public_room_view(room, self_seat)

    async def create_room(
        self,
        code: str,
        name: str,
        token: str,
        party_seat_id: str,
        config_value: dict[str, object],
    ) -> str:
        """Create a room only if this code's Durable Object is still empty."""
        if await self._load():
            return self._result(
                {"error": "이미 사용 중인 방 코드예요.", "code": "ROOM_EXISTS"}, 409
            )
        room = RoomState(
            code=code,
            phase="lobby",
            config=RoomConfig.from_dict(config_value),
            created_at=self._now_ms(),
            seats=[PartySeat(party_seat_id, name, _token_hash(token))],
        )
        await self._save(room)
        await self._broadcast(room)
        return self._result(self._public_view(room, room.seats[0]), 201)

    async def join_room(self, name: str, token: str, party_seat_id: str) -> str:
        """Add an ephemeral party seat while the lobby has capacity."""
        room = await self._load()
        if not room:
            return self._result(
                {"error": "만료되었거나 존재하지 않는 방이에요.", "code": "ROOM_NOT_FOUND"}, 404
            )
        if room.phase != "lobby":
            return self._result({"error": "이미 시작한 방이에요."}, 409)
        if len(room.seats) >= room.config.player_limit:
            return self._result({"error": "방이 가득 찼어요."}, 409)
        if any(seat.name.casefold() == name.casefold() for seat in room.seats):
            return self._result({"error": "이미 사용 중인 이름이에요."}, 409)

        seat = PartySeat(party_seat_id, name, _token_hash(token))
        room.seats.append(seat)
        room.last_activity_at = self._now_ms()
        await self._save(room)
        await self._broadcast(room)
        return self._result(self._public_view(room, seat), 201)

    async def view_room(self, token: str) -> str:
        """Return a participant-filtered snapshot for polling or reconnect."""
        room = await self._load()
        if not room:
            return self._result(
                {"error": "만료되었거나 존재하지 않는 방이에요.", "code": "ROOM_NOT_FOUND"}, 404
            )
        self_seat = self._authenticate(room, token)
        if not self_seat:
            return self._result({"error": "세션이 유효하지 않아요.", "code": "UNAUTHORIZED"}, 401)
        return self._result(self._public_view(room, self_seat))

    async def submit_word(self, token: str, word: str, tokens: list[str]) -> str:
        """Store a validated secret while the party waits for the host."""
        room = await self._load()
        if not room:
            return self._result(
                {"error": "만료되었거나 존재하지 않는 방이에요.", "code": "ROOM_NOT_FOUND"}, 404
            )
        self_seat = self._authenticate(room, token)
        if not self_seat:
            return self._result({"error": "세션이 유효하지 않아요."}, 401)
        if room.phase != "lobby":
            return self._result({"error": "지금은 단어를 바꿀 수 없어요."}, 409)
        self_seat.word = word
        self_seat.tokens = tokens
        room.last_activity_at = self._now_ms()
        await self._save(room)
        await self._broadcast(room)
        return self._result(self._public_view(room, self_seat))

    async def set_player_limit(self, token: str, player_limit: int) -> str:
        """Let the host change the lobby capacity without removing participants."""
        room = await self._load()
        if not room:
            return self._result(
                {"error": "만료되었거나 존재하지 않는 방이에요.", "code": "ROOM_NOT_FOUND"}, 404
            )
        self_seat = self._authenticate(room, token)
        if not self_seat:
            return self._result({"error": "세션이 유효하지 않아요."}, 401)
        if self_seat is not room.seats[0]:
            return self._result({"error": "방장만 정원을 바꿀 수 있어요."}, 403)
        if room.phase != "lobby":
            return self._result({"error": "대기실에서만 정원을 바꿀 수 있어요."}, 409)
        if not 2 <= player_limit <= 9:
            return self._result({"error": "참가 정원은 2명부터 9명까지예요."}, 400)
        if player_limit < len(room.seats):
            return self._result({"error": "현재 참가자 수보다 정원을 줄일 수 없어요."}, 409)
        room.config.player_limit = player_limit
        room.last_activity_at = self._now_ms()
        await self._save(room)
        await self._broadcast(room)
        return self._result(self._public_view(room, self_seat))

    async def start_round(self, token: str) -> str:
        """Start when the host confirms that every current participant is ready."""
        room = await self._load()
        if not room:
            return self._result(
                {"error": "만료되었거나 존재하지 않는 방이에요.", "code": "ROOM_NOT_FOUND"}, 404
            )
        self_seat = self._authenticate(room, token)
        if not self_seat:
            return self._result({"error": "세션이 유효하지 않아요."}, 401)
        if self_seat is not room.seats[0]:
            return self._result({"error": "방장만 게임을 시작할 수 있어요."}, 403)
        if room.phase != "lobby":
            return self._result({"error": "이미 시작한 게임이에요."}, 409)
        if len(room.seats) < 2:
            return self._result({"error": "두 명 이상 모여야 시작할 수 있어요."}, 409)
        if not all(seat.tokens for seat in room.seats):
            return self._result({"error": "모든 참가자가 단어를 정해야 해요."}, 409)
        assignment = random_derangement(len(room.seats))
        for index, seat in enumerate(room.seats):
            seat.answer_seat_id = room.seats[assignment[index]].seat_id
        room.phase = "playing"
        room.round_id = uuid.uuid4().hex
        room.last_activity_at = self._now_ms()
        await self._save(room)
        await self._broadcast(room)
        return self._result(self._public_view(room, self_seat))

    async def next_round(self, token: str) -> str:
        """Return the same party to the lobby with fresh round-scoped state."""
        room = await self._load()
        if not room:
            return self._result(
                {"error": "만료되었거나 존재하지 않는 방이에요.", "code": "ROOM_NOT_FOUND"}, 404
            )
        self_seat = self._authenticate(room, token)
        if not self_seat:
            return self._result({"error": "세션이 유효하지 않아요."}, 401)
        if self_seat is not room.seats[0]:
            return self._result({"error": "방장만 다음 판을 준비할 수 있어요."}, 403)
        if room.phase != "finished":
            return self._result({"error": "게임이 끝난 뒤 다음 판을 시작할 수 있어요."}, 409)
        for seat in room.seats:
            seat.word = None
            seat.tokens = None
            seat.answer_seat_id = None
            seat.guesses = []
            seat.finished = False
            seat.solved = False
            seat.last_elapsed_ms = None
            seat.finish_elapsed_ms = None
        room.phase = "lobby"
        room.round_id = None
        room.last_activity_at = self._now_ms()
        await self._save(room)
        await self._broadcast(room)
        return self._result(self._public_view(room, self_seat))

    async def submit_guess(
        self,
        token: str,
        word: str,
        tokens: list[str],
        elapsed_ms: int,
    ) -> str:
        """Score one validated guess and finish the room when all seats finish."""
        room = await self._load()
        if not room:
            return self._result(
                {"error": "만료되었거나 존재하지 않는 방이에요.", "code": "ROOM_NOT_FOUND"}, 404
            )
        self_seat = self._authenticate(room, token)
        if not self_seat:
            return self._result({"error": "세션이 유효하지 않아요."}, 401)
        if room.phase != "playing":
            return self._result({"error": "게임이 진행 중이 아니에요."}, 409)
        if self_seat.finished:
            return self._result({"error": "이미 이번 게임을 마쳤어요."}, 409)

        answer_seat = next(
            (seat for seat in room.seats if seat.seat_id == self_seat.answer_seat_id), None
        )
        if not answer_seat or not answer_seat.tokens:
            return self._result({"error": "배정된 정답을 찾지 못했어요."}, 500)
        try:
            validated_elapsed_ms = validate_elapsed_ms(elapsed_ms, self_seat.last_elapsed_ms)
        except ValueError as error:
            return self._result({"error": str(error)}, 400)
        states = score_tokens(answer_seat.tokens, tokens)
        self_seat.guesses.append(Guess(word, tokens, states))
        self_seat.last_elapsed_ms = validated_elapsed_ms
        self_seat.finished = is_solved(states) or len(self_seat.guesses) >= room.config.attempts
        self_seat.solved = is_solved(states)
        if self_seat.finished and self_seat.finish_elapsed_ms is None:
            self_seat.finish_elapsed_ms = validated_elapsed_ms
        if all(seat.finished for seat in room.seats):
            room.phase = "finished"
        room.last_activity_at = self._now_ms()
        await self._save(room)
        await self._broadcast(room)
        return self._result(self._public_view(room, self_seat))
