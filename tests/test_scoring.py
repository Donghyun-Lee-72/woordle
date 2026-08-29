"""Tests for duplicate-aware Wordle marks."""

from roundword.hangul import tokenize_korean
from roundword.scoring import is_solved, score_tokens


def test_exact_matches_consume_repeated_tokens_first() -> None:
    states = score_tokens(list("apple"), list("ppppp"))
    assert states == ["absent", "correct", "correct", "absent", "absent"]


def test_korean_repeated_jamo_never_over_credit_yellow() -> None:
    states = score_tokens(tokenize_korean("까치"), tokenize_korean("사과"))
    assert states == ["absent", "present", "present", "absent", "absent"]


def test_all_correct_marks_are_solved() -> None:
    assert is_solved(score_tokens(list("apple"), list("apple")))
