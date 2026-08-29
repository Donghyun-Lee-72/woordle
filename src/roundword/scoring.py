"""Frequency-aware Wordle scoring shared by Korean and English modes."""

from __future__ import annotations

from collections import Counter

from .models import TileState


def score_tokens(answer: list[str], guess: list[str]) -> list[TileState]:
    """Score a guess using exact matches first, then remaining token counts.

    The two-pass algorithm prevents repeated guess tokens from receiving more
    yellow marks than the answer actually contains.
    """
    if len(answer) != len(guess):
        raise ValueError("토큰 길이가 일치하지 않습니다.")

    states: list[TileState] = ["absent"] * len(answer)
    remaining: Counter[str] = Counter()

    for index, answer_token in enumerate(answer):
        if answer_token == guess[index]:
            states[index] = "correct"
        else:
            remaining[answer_token] += 1

    for index, guess_token in enumerate(guess):
        if states[index] == "correct":
            continue
        if remaining[guess_token] > 0:
            states[index] = "present"
            remaining[guess_token] -= 1

    return states


def is_solved(states: list[TileState]) -> bool:
    """Return whether every token is an exact-position match."""
    return all(state == "correct" for state in states)
