"""Regression tests for the public Korean jamo contract."""

import pytest

from roundword.hangul import normalize_english_word, tokenize_korean, tokenize_word


@pytest.mark.parametrize(
    ("word", "expected"),
    [
        ("까치", ["ㄱ", "ㄱ", "ㅏ", "ㅊ", "ㅣ"]),
        ("사과", ["ㅅ", "ㅏ", "ㄱ", "ㅗ", "ㅏ"]),
        ("값", ["ㄱ", "ㅏ", "ㅂ", "ㅅ"]),
        ("왜", ["ㅇ", "ㅗ", "ㅏ", "ㅣ"]),
    ],
)
def test_korean_syllables_expand_to_basic_jamo(word: str, expected: list[str]) -> None:
    assert tokenize_korean(word) == expected


def test_compatibility_jamo_input_is_rejected() -> None:
    with pytest.raises(ValueError):
        tokenize_korean("ㄱㅏ")


def test_english_is_normalized_to_lowercase_ascii() -> None:
    assert normalize_english_word(" Apple ") == "apple"
    assert tokenize_word(" Apple ", "en") == ["a", "p", "p", "l", "e"]


@pytest.mark.parametrize("word", ["can't", "ice-cream", "café", "한글"])
def test_english_punctuation_and_mixed_scripts_are_rejected(word: str) -> None:
    with pytest.raises(ValueError):
        normalize_english_word(word)
