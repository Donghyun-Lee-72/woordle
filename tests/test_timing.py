"""Tests for client-timing protocol and pure ranking math."""

import pytest

from roundword.models import Guess, PartySeat, RoomConfig, RoomState
from roundword.timing import MAX_GUESS_ELAPSED_MS, rank_by_finish_elapsed_ms, validate_elapsed_ms
from roundword.views import public_room_view


def test_validate_elapsed_ms_requires_integer_and_range():
    assert validate_elapsed_ms(0) == 0
    assert validate_elapsed_ms(MAX_GUESS_ELAPSED_MS) == MAX_GUESS_ELAPSED_MS
    with pytest.raises(ValueError):
        validate_elapsed_ms("1000")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        validate_elapsed_ms(True)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        validate_elapsed_ms(-1)
    with pytest.raises(ValueError):
        validate_elapsed_ms(MAX_GUESS_ELAPSED_MS + 1)


def test_validate_elapsed_ms_is_monotonic_per_seat():
    assert validate_elapsed_ms(20_000, 19_999) == 20_000
    with pytest.raises(ValueError):
        validate_elapsed_ms(19_999, 20_000)


def test_view_ranking_is_pure_joint_ranks_and_dnf():
    seats = [
        PartySeat(
            "seat-a",
            "A",
            "token-a",
            word="secret-a",
            tokens=["a"],
            answer_seat_id="seat-b",
            finished=True,
            solved=True,
            last_elapsed_ms=1_234,
            finish_elapsed_ms=1_234,
        ),
        PartySeat(
            "seat-b",
            "B",
            "token-b",
            word="secret-b",
            tokens=["b"],
            answer_seat_id="seat-c",
            finished=True,
            solved=True,
            last_elapsed_ms=1_234,
            finish_elapsed_ms=1_234,
        ),
        PartySeat(
            "seat-c",
            "C",
            "token-c",
            word="secret-c",
            tokens=["c"],
            answer_seat_id="seat-a",
            finished=True,
            solved=True,
            last_elapsed_ms=1_300,
            finish_elapsed_ms=1_300,
        ),
        PartySeat(
            "seat-d",
            "D",
            "token-d",
            word="secret-d",
            tokens=["d"],
            answer_seat_id="seat-c",
            finished=True,
            solved=False,
            last_elapsed_ms=20_000,
            finish_elapsed_ms=20_000,
        ),
    ]
    room = RoomState("1234", "finished", RoomConfig("en", 4, 4), seats, 0, round_id="round-1")
    frame = public_room_view(room, seats[0])
    players = {player["seatId"]: player for player in frame["players"]}
    assert players["seat-a"]["rank"] == 1
    assert players["seat-b"]["rank"] == 1
    assert players["seat-c"]["rank"] == 3
    assert players["seat-d"]["rank"] is None
    assert players["seat-d"]["outcome"] == "exhausted"
    assert room.phase == "finished"
    assert frame["winnerCount"] == 3
    assert rank_by_finish_elapsed_ms(seats)["seat-a"] == 1
    assert rank_by_finish_elapsed_ms(seats)["seat-b"] == 1
    assert rank_by_finish_elapsed_ms(seats)["seat-c"] == 3


def test_view_infers_solved_from_previous_guess_history_when_explicit_flag_missing():
    solved_guess = Guess(
        "apple",
        ["a", "p", "p", "l", "e"],
        ["correct", "correct", "correct", "correct", "correct"],
    )
    seat = PartySeat(
        "legacy",
        "Legacy",
        "token",
        word="legacy",
        tokens=["l", "e", "g", "a", "c", "y"],
        answer_seat_id="legacy",
        guesses=[solved_guess],
        finished=True,
    )
    room = RoomState("1234", "playing", RoomConfig("en", 5, 5), [seat], 0, round_id="round-legacy")
    frame = public_room_view(room, seat)
    assert frame["players"][0]["isSolved"] is True
    assert frame["players"][0]["finishElapsedMs"] is None
    assert frame["players"][0]["rank"] is None


def test_view_exposes_only_requesting_seats_last_elapsed_at_top_level():
    first = PartySeat("first", "First", "token-1", last_elapsed_ms=1_234)
    second = PartySeat("second", "Second", "token-2", last_elapsed_ms=9_876)
    room = RoomState(
        "1234", "playing", RoomConfig("en", 2, 5), [first, second], 0, round_id="round"
    )

    frame = public_room_view(room, first)

    assert frame["selfLastElapsedMs"] == 1_234
    assert all("lastElapsedMs" not in player for player in frame["players"])
    assert all("selfLastElapsedMs" not in player for player in frame["players"])
