"""Validation ordering for word and timed-guess submissions."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from .timing import MAX_GUESS_ELAPSED_MS


async def validate_action_input(
    body: dict[str, object],
    room_payload: dict[str, Any],
    action: str,
    dictionary_validator: Callable[[str, str, int], Awaitable[Any]],
) -> tuple[Any, int]:
    """Validate cheap protocol fields before making a dictionary network request."""
    elapsed_ms = 0
    if action == "guess" and room_payload.get("phase") == "playing":
        candidate = body.get("elapsedMs")
        if (
            not isinstance(candidate, int)
            or isinstance(candidate, bool)
            or candidate < 0
            or candidate > MAX_GUESS_ELAPSED_MS
        ):
            raise ValueError("elapsedMs는 0부터 21,600,000 사이의 정수여야 합니다.")
        elapsed_ms = candidate
    config = room_payload["config"]
    validated = await dictionary_validator(
        str(body.get("word", "")), config["language"], config["tokenLength"]
    )
    return validated, elapsed_ms
