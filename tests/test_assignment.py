"""Tests for fair party-seat word assignment."""

from roundword.assignment import random_derangement


def test_every_supported_room_size_has_no_self_assignment() -> None:
    for size in range(2, 10):
        for _ in range(100):
            assignment = random_derangement(size)
            assert len(set(assignment)) == size
            assert all(value != index for index, value in enumerate(assignment))


def test_two_players_always_swap() -> None:
    assert random_derangement(2) == [1, 0]
