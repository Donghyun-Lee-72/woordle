from woordle.expiry import (
    FINISHED_TTL_MS,
    HARD_LIFETIME_MS,
    IDLE_TTL_MS,
    ExpiryPolicy,
    expiry_at,
    expiry_policy_from_overrides,
    is_expired,
    should_schedule_alarm,
)


def test_lobby_and_playing_expire_after_thirty_minutes_of_activity():
    policy = ExpiryPolicy()
    assert expiry_at(10, 100, "lobby", policy) == 1_800_100
    assert expiry_at(10, 100, "playing", policy) == 1_800_100


def test_finished_room_expires_after_ten_minutes_and_at_the_boundary():
    assert not is_expired(0, 100, "finished", 600_099)
    assert is_expired(0, 100, "finished", 600_100)


def test_hard_lifetime_wins_over_recent_activity():
    policy = ExpiryPolicy(idle_ttl_ms=1_000, finished_ttl_ms=500, hard_lifetime_ms=600)
    assert expiry_at(0, 500, "playing", policy) == 600
    assert is_expired(0, 500, "playing", 600, policy)


def test_matching_alarm_is_not_rewritten_but_changed_deadline_is_rescheduled():
    assert not should_schedule_alarm(1_800_000, 1_800_000)
    assert should_schedule_alarm(None, 1_800_000)
    assert should_schedule_alarm(1_800_000, 1_800_001)


def test_ttl_overrides_can_shorten_but_never_extend_retention():
    policy = expiry_policy_from_overrides(
        {
            "ROOM_IDLE_TTL_MS": IDLE_TTL_MS + 1,
            "ROOM_FINISHED_TTL_MS": "250",
            "ROOM_HARD_LIFETIME_MS": HARD_LIFETIME_MS + 1,
        }
    )

    assert policy.idle_ttl_ms == IDLE_TTL_MS
    assert policy.finished_ttl_ms == 250
    assert policy.hard_lifetime_ms == HARD_LIFETIME_MS


def test_malformed_or_nonpositive_ttl_overrides_use_defaults():
    policy = expiry_policy_from_overrides(
        {
            "ROOM_IDLE_TTL_MS": "not-a-number",
            "ROOM_FINISHED_TTL_MS": 0,
            "ROOM_HARD_LIFETIME_MS": -1,
        }
    )

    assert policy.idle_ttl_ms == IDLE_TTL_MS
    assert policy.finished_ttl_ms == FINISHED_TTL_MS
    assert policy.hard_lifetime_ms == HARD_LIFETIME_MS
