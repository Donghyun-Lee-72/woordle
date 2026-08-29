"""Pure helpers for timing validation and ranking outcomes."""

from __future__ import annotations

from collections.abc import Sequence

from .models import PartySeat

MAX_GUESS_ELAPSED_MS = 21_600_000


def validate_elapsed_ms(value: int | bool, last_elapsed_ms: int | None = None) -> int:
    """Validate guess elapsed time and optional monotonic progression."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("elapsedMs는 정수여야 합니다.")
    if not (0 <= value <= MAX_GUESS_ELAPSED_MS):
        raise ValueError("elapsedMs의 범위를 벗어났습니다.")
    if last_elapsed_ms is not None and value < last_elapsed_ms:
        raise ValueError("elapsedMs는 좌석별로 감소할 수 없습니다.")
    return value


def rank_by_finish_elapsed_ms(seats: Sequence[PartySeat]) -> dict[str, int | None]:
    """Assign competition ranks (1, 1, 3) for solved seats only."""
    seat_ids = {seat.seat_id: None for seat in seats}
    solved = [
        (seat.seat_id, int(seat.finish_elapsed_ms))
        for seat in seats
        if seat.solved and seat.finish_elapsed_ms is not None
    ]
    solved.sort(key=lambda item: item[1])
    last_finished = None
    current_rank = 0
    for index, (seat_id, finished_ms) in enumerate(solved, start=1):
        if last_finished is None or finished_ms != last_finished:
            current_rank = index
        seat_ids[seat_id] = current_rank
        last_finished = finished_ms
    return seat_ids
