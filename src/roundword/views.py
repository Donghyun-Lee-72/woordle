"""Pure participant-filtered room snapshots."""

from __future__ import annotations

from .models import PartySeat, RoomState
from .scoring import is_solved
from .timing import rank_by_finish_elapsed_ms


def _seat_solved(seat: PartySeat) -> bool:
    if seat.solved:
        return True
    return any(is_solved(guess.states) for guess in seat.guesses)


def public_room_view(room: RoomState, self_seat: PartySeat) -> dict[str, object]:
    """Return only the state that the requesting participant may see."""
    ranks = rank_by_finish_elapsed_ms(room.seats)
    winner_count = sum(1 for seat in room.seats if _seat_solved(seat) and seat.finished)
    result = {
        "code": room.code,
        "phase": room.phase,
        "config": room.config.to_client(),
        "roundId": room.round_id,
        "selfSeatId": self_seat.seat_id,
        "selfLastElapsedMs": self_seat.last_elapsed_ms,
        "guesses": [guess.to_client() for guess in self_seat.guesses],
        "answerLength": room.config.token_length,
        "winnerCount": winner_count,
        "players": [
            {
                "seatId": seat.seat_id,
                "name": seat.name,
                "isHost": index == 0,
                "isReady": seat.word is not None,
                "isFinished": seat.finished,
                "isSolved": _seat_solved(seat),
                "outcome": (
                    "solved" if _seat_solved(seat) else "exhausted" if seat.finished else "playing"
                ),
                "finishElapsedMs": seat.finish_elapsed_ms,
                "rank": ranks.get(seat.seat_id),
            }
            for index, seat in enumerate(room.seats)
        ],
    }
    if room.phase == "finished":
        names = {seat.seat_id: seat.name for seat in room.seats}
        result["results"] = [
            {
                "seatId": seat.seat_id,
                "name": seat.name,
                "answerOwnerName": names.get(seat.answer_seat_id or "", ""),
                "answer": next(
                    (answer.word for answer in room.seats if answer.seat_id == seat.answer_seat_id),
                    None,
                ),
                "guesses": [guess.to_client() for guess in seat.guesses],
                "outcome": "solved" if _seat_solved(seat) else "exhausted",
                "finishElapsedMs": seat.finish_elapsed_ms,
                "rank": ranks.get(seat.seat_id),
            }
            for seat in room.seats
        ]
    return result
