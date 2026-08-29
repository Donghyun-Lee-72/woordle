"""Pure room-expiry policy shared by the Durable Object and tests."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

RoomPhase = Literal["lobby", "playing", "finished"]

IDLE_TTL_MS = 30 * 60 * 1000
FINISHED_TTL_MS = 10 * 60 * 1000
HARD_LIFETIME_MS = 6 * 60 * 60 * 1000


@dataclass(frozen=True, slots=True)
class ExpiryPolicy:
    idle_ttl_ms: int = IDLE_TTL_MS
    finished_ttl_ms: int = FINISHED_TTL_MS
    hard_lifetime_ms: int = HARD_LIFETIME_MS


DEFAULT_EXPIRY_POLICY = ExpiryPolicy()


def bounded_ttl(raw: object, default: int, maximum: int) -> int:
    """Accept only positive integer overrides that cannot lengthen retention."""
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return default
    return min(value, maximum) if value > 0 else default


def expiry_policy_from_overrides(overrides: Mapping[str, object]) -> ExpiryPolicy:
    """Build the local/staging policy without allowing longer data retention."""
    return ExpiryPolicy(
        idle_ttl_ms=bounded_ttl(overrides.get("ROOM_IDLE_TTL_MS"), IDLE_TTL_MS, IDLE_TTL_MS),
        finished_ttl_ms=bounded_ttl(
            overrides.get("ROOM_FINISHED_TTL_MS"), FINISHED_TTL_MS, FINISHED_TTL_MS
        ),
        hard_lifetime_ms=bounded_ttl(
            overrides.get("ROOM_HARD_LIFETIME_MS"), HARD_LIFETIME_MS, HARD_LIFETIME_MS
        ),
    )


def expiry_at(
    created_at: int,
    last_activity_at: int,
    phase: RoomPhase,
    policy: ExpiryPolicy = DEFAULT_EXPIRY_POLICY,
) -> int:
    """Return the earlier of activity expiry and the room's absolute lifetime."""
    activity_ttl = policy.finished_ttl_ms if phase == "finished" else policy.idle_ttl_ms
    return min(last_activity_at + activity_ttl, created_at + policy.hard_lifetime_ms)


def is_expired(
    created_at: int,
    last_activity_at: int,
    phase: RoomPhase,
    now_ms: int,
    policy: ExpiryPolicy = DEFAULT_EXPIRY_POLICY,
) -> bool:
    return now_ms >= expiry_at(created_at, last_activity_at, phase, policy)


def should_schedule_alarm(current_alarm_at: int | None, target_alarm_at: int) -> bool:
    """Keep an existing matching alarm instead of issuing a redundant write."""
    return current_alarm_at != target_alarm_at
