import json

import pytest

from roundword.models import Guess, PartySeat, RoomConfig, RoomState, backfill_playing_round_id
from roundword.realtime import (
    TICKET_TTL_MS,
    client_frame_reply,
    close_reply,
    consume_ticket,
    issue_ticket,
    parse_socket_protocol,
    snapshot_frame,
    socket_protocol,
)
from roundword.views import public_room_view


def test_ticket_is_one_use_and_never_stores_its_plaintext():
    ticket, tickets = issue_ticket([], "seat-a", 100)
    seat, remaining = consume_ticket(tickets, ticket, 100 + TICKET_TTL_MS)
    assert seat == "seat-a"
    assert remaining == []
    assert consume_ticket(remaining, ticket, 100 + TICKET_TTL_MS) == (None, [])
    assert ticket not in str(tickets[0].to_storage())


@pytest.mark.parametrize(
    "value",
    [
        None,
        "",
        "roundword.v1.",
        "roundword.v1.a,b",
        "other.ticket",
        "roundword.v1.bad=",
        "roundword.v1.two words",
    ],
)
def test_socket_protocol_parser_rejects_non_single_or_malformed_protocol(value):
    assert parse_socket_protocol(value) is None


def test_socket_protocol_parser_only_accepts_the_versioned_ticket_token():
    ticket = "Abcdef0123_-"
    assert socket_protocol(ticket) == "roundword.v1.Abcdef0123_-"
    assert parse_socket_protocol(socket_protocol(ticket)) == ticket


def test_ticket_expiry_boundary_and_purge_do_not_grow_storage():
    ticket, tickets = issue_ticket([], "seat-a", 100)
    assert consume_ticket(tickets, ticket, 30_099)[0] == "seat-a"
    assert consume_ticket(tickets, ticket, 30_101) == (None, [])

    _, tickets = issue_ticket(tickets, "seat-a", 30_101)
    assert len(tickets) == 1
    _, tickets = issue_ticket(tickets, "seat-a", 60_102)
    assert len(tickets) == 1


def test_snapshot_frame_is_versioned():
    assert snapshot_frame({"code": "1234"}) == (
        '{"type": "room_snapshot", "v": 1, "room": {"code": "1234"}}'
    )


def test_old_room_storage_restores_without_tickets():
    room = RoomState("1234", "lobby", RoomConfig("en", 2, 5), [], 1)
    raw = room.to_storage()
    raw.pop("tickets")
    raw.pop("last_activity_at")
    raw.pop("round_id")
    for seat in raw["seats"]:
        seat.pop("solved", None)
        seat.pop("last_elapsed_ms", None)
        seat.pop("finish_elapsed_ms", None)
    restored = RoomState.from_storage(raw)
    assert restored.tickets == []
    assert restored.last_activity_at == 1


def test_legacy_playing_room_gets_persistable_round_id_without_activity_change():
    seat = PartySeat("seat-a", "A", "token", last_elapsed_ms=2_000)
    room = RoomState("1234", "playing", RoomConfig("en", 2, 5), [seat], 100)
    raw = room.to_storage()
    raw.pop("round_id")
    restored = RoomState.from_storage(raw)
    original_activity = restored.last_activity_at

    assert backfill_playing_round_id(restored, "generated-round") is True
    assert restored.round_id == "generated-round"
    assert restored.last_activity_at == original_activity
    assert restored.to_storage()["round_id"] == "generated-round"
    assert public_room_view(restored, restored.seats[0])["roundId"] == "generated-round"
    assert backfill_playing_round_id(restored, "replacement") is False
    assert restored.round_id == "generated-round"


def test_three_seat_snapshot_frames_are_isolated_per_participant():
    seats = [
        PartySeat(
            "seat-a",
            "A",
            "token-hash-a",
            "secret-a",
            ["secret-token-a"],
            "seat-b",
            [Guess("guess-a", ["g", "a"], ["absent", "correct"])],
        ),
        PartySeat(
            "seat-b",
            "B",
            "token-hash-b",
            "secret-b",
            ["secret-token-b"],
            "seat-c",
            [Guess("guess-b", ["g", "b"], ["absent", "correct"])],
        ),
        PartySeat(
            "seat-c",
            "C",
            "token-hash-c",
            "secret-c",
            ["secret-token-c"],
            "seat-a",
            [Guess("guess-c", ["g", "c"], ["absent", "correct"])],
        ),
    ]
    room = RoomState("1234", "playing", RoomConfig("en", 3, 2), seats, 1)

    for recipient in seats:
        frame = json.loads(snapshot_frame(public_room_view(room, recipient)))
        assert frame["type"] == "room_snapshot"
        assert frame["room"]["selfSeatId"] == recipient.seat_id
        assert frame["room"]["selfLastElapsedMs"] == recipient.last_elapsed_ms
        assert frame["room"]["guesses"] == [recipient.guesses[0].to_client()]
        serialized = json.dumps(frame, sort_keys=True)
        assert '"answer_seat_id"' not in serialized
        assert '"token_hash"' not in serialized
        for other in (seat for seat in seats if seat is not recipient):
            assert other.word not in serialized
            assert json.dumps(other.tokens) not in serialized
            assert other.token_hash not in serialized
            assert other.guesses[0].word not in serialized

        assert "word" not in frame["room"]
        assert "tokens" not in frame["room"]
        assert "answer_seat_id" not in frame["room"]
        assert "token_hash" not in frame["room"]
        assert all("answer_seat_id" not in player for player in frame["room"]["players"])
        assert all("token_hash" not in player for player in frame["room"]["players"])
        assert all("lastElapsedMs" not in player for player in frame["room"]["players"])
        assert all("selfLastElapsedMs" not in player for player in frame["room"]["players"])


def test_finished_snapshot_reveals_round_answers_and_guess_records():
    seats = [
        PartySeat(
            "seat-a",
            "A",
            "token-a",
            "apple",
            list("apple"),
            "seat-b",
            [Guess("table", list("table"), ["correct"] * 5)],
            finished=True,
            solved=True,
            finish_elapsed_ms=1_200,
        ),
        PartySeat(
            "seat-b",
            "B",
            "token-b",
            "table",
            list("table"),
            "seat-a",
            [Guess("grape", list("grape"), ["absent"] * 5)],
            finished=True,
            finish_elapsed_ms=2_000,
        ),
    ]
    room = RoomState("1234", "finished", RoomConfig("en", 2, 5), seats, 1, round_id="round-1")

    view = public_room_view(room, seats[0])
    results = {result["seatId"]: result for result in view["results"]}
    assert results["seat-a"]["answerOwnerName"] == "B"
    assert results["seat-a"]["answer"] == "table"
    assert results["seat-a"]["guesses"] == [seats[0].guesses[0].to_client()]
    assert results["seat-b"]["answer"] == "apple"


def test_playing_snapshot_does_not_expose_finished_result_shape():
    seat = PartySeat("seat-a", "A", "token", "apple", list("apple"))
    room = RoomState("1234", "playing", RoomConfig("en", 2, 5), [seat], 1)
    assert "results" not in public_room_view(room, seat)


@pytest.mark.parametrize("message", ["{}", '{"type":"unknown"}', "not json", 7])
def test_unknown_client_frames_have_no_reply_or_state_effect(message):
    assert client_frame_reply(message) is None


def test_ping_is_the_only_supported_client_frame():
    assert client_frame_reply('{"type":"ping"}') == '{"type":"pong","v":1}'
    assert client_frame_reply('{"type":"ping", "extra": true}') is None


@pytest.mark.parametrize("code", [0, 999, 1004, 1005, 1006, 1015, 1016, 2999, 5000, True])
def test_close_reply_replaces_reserved_or_invalid_codes(code):
    assert close_reply(code, "peer reason")[0] == 1000


def test_close_reply_preserves_valid_code_and_utf8_reason_limit():
    code, reason = close_reply(4001, "한" * 100)
    assert code == 4001
    assert len(reason.encode("utf-8")) <= 123
    assert reason.encode("utf-8").decode("utf-8") == reason
