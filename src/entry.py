"""Cloudflare Python Worker entry point for the RoundWord HTTP API."""

from __future__ import annotations

import json
import random
import uuid
from urllib.parse import urlparse

from workers import Response, WorkerEntrypoint

from roundword.action_validation import validate_action_input
from roundword.dictionary import DictionaryUnavailable, validate_dictionary_word
from roundword.room import Room


def _json_response(payload: object, status: int = 200) -> Response:
    """Build a UTF-8 JSON response without relying on implicit FFI conversion."""
    return Response(
        json.dumps(payload, ensure_ascii=False),
        status=status,
        headers={"content-type": "application/json; charset=utf-8"},
    )


def _unpack_room_result(raw: str) -> tuple[object, int]:
    """Decode the explicit JSON envelope returned by Room RPC methods."""
    value = json.loads(raw)
    return value["payload"], int(value["status"])


def _clean_name(value: object) -> str:
    """Validate a short display name without creating a persistent identity."""
    name = str(value or "").strip()[:12]
    if not name:
        raise ValueError("이름을 입력해 주세요.")
    return name


async def _request_json(request) -> dict[str, object]:
    """Parse a request body through text to keep the Python/JS boundary predictable."""
    return json.loads(await request.text())


class Default(WorkerEntrypoint):
    """Route public API requests and static assets at Cloudflare's edge."""

    def _room(self, code: str):
        return self.env.ROOMS.getByName(code)

    @staticmethod
    def _token(request) -> str:
        authorization = request.headers.get("authorization") or ""
        return authorization[7:] if authorization.lower().startswith("bearer ") else ""

    async def _create_room(self, request) -> Response:
        body = await _request_json(request)
        config = {
            "language": "en" if body.get("language") == "en" else "ko",
            "playerLimit": min(9, max(2, int(body.get("playerLimit", 2)))),
            "tokenLength": min(7, max(4, int(body.get("tokenLength", 5)))),
            "attempts": 5,
        }
        name = _clean_name(body.get("name"))
        for _ in range(20):
            code = str(random.randint(1000, 9999))
            token = uuid.uuid4().hex + uuid.uuid4().hex
            party_seat_id = str(uuid.uuid4())
            raw = await self._room(code).create_room(code, name, token, party_seat_id, config)
            room, status = _unpack_room_result(raw)
            if status != 409:
                return _json_response(
                    {
                        "room": room,
                        "session": {"roomCode": code, "partySeatId": party_seat_id, "token": token},
                    },
                    status,
                )
        return _json_response({"error": "빈 방 코드를 찾지 못했어요."}, 503)

    async def _join_room(self, request, code: str) -> Response:
        if len(code) != 4 or not code.isdigit():
            return _json_response({"error": "방 코드는 숫자 네 자리예요."}, 400)
        name = _clean_name((await _request_json(request)).get("name"))
        token = uuid.uuid4().hex + uuid.uuid4().hex
        party_seat_id = str(uuid.uuid4())
        raw = await self._room(code).join_room(name, token, party_seat_id)
        room, status = _unpack_room_result(raw)
        if status >= 400:
            return _json_response(room, status)
        return _json_response(
            {
                "room": room,
                "session": {"roomCode": code, "partySeatId": party_seat_id, "token": token},
            },
            status,
        )

    async def _validated_action(self, request, code: str, action: str) -> Response:
        token = self._token(request)
        room_payload, room_status = _unpack_room_result(await self._room(code).view_room(token))
        if room_status >= 400:
            return _json_response(room_payload, room_status)
        body = await _request_json(request)

        async def dictionary_validator(value, language, expected_length):
            key = getattr(self.env, "STDICT_API_KEY", None)
            return await validate_dictionary_word(
                value,
                language,
                expected_length,
                str(key) if key else None,
            )

        try:
            validated, elapsed_ms = await validate_action_input(
                body, room_payload, action, dictionary_validator
            )
        except ValueError as error:
            return _json_response({"error": str(error)}, 400)
        room_stub = self._room(code)
        if action == "word":
            raw = await room_stub.submit_word(token, validated.word, validated.tokens)
        else:
            raw = await room_stub.submit_guess(token, validated.word, validated.tokens, elapsed_ms)
        payload, status = _unpack_room_result(raw)
        return _json_response(payload, status)

    async def _socket_ticket(self, request, code: str) -> Response:
        payload, status = _unpack_room_result(
            await self._room(code).issue_socket_ticket(self._token(request))
        )
        return _json_response(payload, status)

    async def _socket(self, request, code: str):
        if (request.headers.get("upgrade") or "").lower() != "websocket":
            return _json_response({"error": "WebSocket upgrade가 필요해요."}, 426)
        # This is deliberately a direct DO fetch, which preserves the 101 response.
        return await self._room(code).fetch(request.js_object)

    async def fetch(self, request):
        """Handle API routes first and fall through to the React static assets."""
        try:
            path = urlparse(request.url).path
            parts = [part for part in path.split("/") if part]
            method = request.method.upper()

            if path == "/api/health" and method == "GET":
                has_stdict = bool(getattr(self.env, "STDICT_API_KEY", None))
                return _json_response(
                    {
                        "ok": True,
                        "service": "roundword-python",
                        "dictionary": {
                            "providers": {
                                "ko": "stdict.korean.go.kr" if has_stdict else "ko.wiktionary.org",
                                "en": "en.wiktionary.org",
                            },
                            "transport": {"ko": "GET" if has_stdict else "POST", "en": "POST"},
                            "cache": "none",
                        },
                    }
                )
            if path == "/api/rooms" and method == "POST":
                return await self._create_room(request)
            if len(parts) >= 3 and parts[:2] == ["api", "rooms"]:
                code = parts[2]
                if len(parts) == 4 and parts[3] == "join" and method == "POST":
                    return await self._join_room(request, code)
                if len(parts) == 3 and method == "GET":
                    payload, status = _unpack_room_result(
                        await self._room(code).view_room(self._token(request))
                    )
                    return _json_response(payload, status)
                if len(parts) == 4 and parts[3] == "socket-ticket" and method == "POST":
                    return await self._socket_ticket(request, code)
                if len(parts) == 4 and parts[3] == "socket" and method == "GET":
                    return await self._socket(request, code)
                if len(parts) == 4 and parts[3] in {"word", "guess"} and method == "POST":
                    return await self._validated_action(request, code, parts[3])
                if len(parts) == 4 and parts[3] == "start" and method == "POST":
                    payload, status = _unpack_room_result(
                        await self._room(code).start_round(self._token(request))
                    )
                    return _json_response(payload, status)
                if len(parts) == 4 and parts[3] == "next-round" and method == "POST":
                    payload, status = _unpack_room_result(
                        await self._room(code).next_round(self._token(request))
                    )
                    return _json_response(payload, status)
                if len(parts) == 4 and parts[3] == "player-limit" and method == "PATCH":
                    body = await _request_json(request)
                    payload, status = _unpack_room_result(
                        await self._room(code).set_player_limit(
                            self._token(request), int(body.get("playerLimit", 0))
                        )
                    )
                    return _json_response(payload, status)
            if path.startswith("/api/"):
                return _json_response({"error": "요청을 찾지 못했어요."}, 404)
            return await self.env.ASSETS.fetch(request)
        except (ValueError, TypeError, json.JSONDecodeError) as error:
            return _json_response({"error": str(error)}, 400)
        except DictionaryUnavailable:
            return _json_response({"error": "사전 서비스를 일시적으로 사용할 수 없어요."}, 503)
        except Exception:
            return _json_response({"error": "서버가 요청을 처리하지 못했어요."}, 500)


__all__ = ["Default", "Room"]
