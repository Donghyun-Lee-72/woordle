"""Normalize words and expand modern Korean syllables into 24 basic jamo."""

from __future__ import annotations

import re
import unicodedata
from typing import Literal

INITIALS = tuple("ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ")
MEDIALS = tuple("ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ")
FINALS = (
    "",
    "ㄱ",
    "ㄲ",
    "ㄳ",
    "ㄴ",
    "ㄵ",
    "ㄶ",
    "ㄷ",
    "ㄹ",
    "ㄺ",
    "ㄻ",
    "ㄼ",
    "ㄽ",
    "ㄾ",
    "ㄿ",
    "ㅀ",
    "ㅁ",
    "ㅂ",
    "ㅄ",
    "ㅅ",
    "ㅆ",
    "ㅇ",
    "ㅈ",
    "ㅊ",
    "ㅋ",
    "ㅌ",
    "ㅍ",
    "ㅎ",
)

EXPANSIONS: dict[str, tuple[str, ...]] = {
    "ㄲ": ("ㄱ", "ㄱ"),
    "ㄸ": ("ㄷ", "ㄷ"),
    "ㅃ": ("ㅂ", "ㅂ"),
    "ㅆ": ("ㅅ", "ㅅ"),
    "ㅉ": ("ㅈ", "ㅈ"),
    "ㅐ": ("ㅏ", "ㅣ"),
    "ㅔ": ("ㅓ", "ㅣ"),
    "ㅒ": ("ㅑ", "ㅣ"),
    "ㅖ": ("ㅕ", "ㅣ"),
    "ㅘ": ("ㅗ", "ㅏ"),
    "ㅙ": ("ㅗ", "ㅏ", "ㅣ"),
    "ㅚ": ("ㅗ", "ㅣ"),
    "ㅝ": ("ㅜ", "ㅓ"),
    "ㅞ": ("ㅜ", "ㅓ", "ㅣ"),
    "ㅟ": ("ㅜ", "ㅣ"),
    "ㅢ": ("ㅡ", "ㅣ"),
    "ㄳ": ("ㄱ", "ㅅ"),
    "ㄵ": ("ㄴ", "ㅈ"),
    "ㄶ": ("ㄴ", "ㅎ"),
    "ㄺ": ("ㄹ", "ㄱ"),
    "ㄻ": ("ㄹ", "ㅁ"),
    "ㄼ": ("ㄹ", "ㅂ"),
    "ㄽ": ("ㄹ", "ㅅ"),
    "ㄾ": ("ㄹ", "ㅌ"),
    "ㄿ": ("ㄹ", "ㅍ"),
    "ㅀ": ("ㄹ", "ㅎ"),
    "ㅄ": ("ㅂ", "ㅅ"),
}


def normalize_korean_word(value: str) -> str:
    """Return NFC Korean text without surrounding or internal whitespace."""
    return re.sub(r"\s+", "", unicodedata.normalize("NFC", value).strip())


def tokenize_korean(value: str) -> list[str]:
    """Expand complete Korean syllables into basic compatibility jamo tokens.

    Double consonants, compound vowels, and final consonant clusters expand into
    sequences drawn from the game's 14 consonants and 10 vowels. A silent initial
    ㅇ counts because it occupies a visible token in the puzzle.
    """
    tokens: list[str] = []
    for character in normalize_korean_word(value):
        codepoint = ord(character)
        if not 0xAC00 <= codepoint <= 0xD7A3:
            raise ValueError("완성형 한글 음절만 입력할 수 있어요.")
        offset = codepoint - 0xAC00
        initial = offset // 588
        medial = (offset % 588) // 28
        final = offset % 28
        for jamo in (INITIALS[initial], MEDIALS[medial]):
            tokens.extend(EXPANSIONS.get(jamo, (jamo,)))
        if final:
            jamo = FINALS[final]
            tokens.extend(EXPANSIONS.get(jamo, (jamo,)))
    return tokens


def normalize_english_word(value: str) -> str:
    """Return lowercase ASCII English or raise for punctuation and mixed scripts."""
    word = unicodedata.normalize("NFKC", value).strip().lower()
    if not re.fullmatch(r"[a-z]+", word):
        raise ValueError("영문 알파벳만 입력할 수 있어요.")
    return word


def normalize_word(value: str, language: Literal["ko", "en"]) -> str:
    """Normalize a word according to the selected room language."""
    return normalize_korean_word(value) if language == "ko" else normalize_english_word(value)


def tokenize_word(value: str, language: Literal["ko", "en"]) -> list[str]:
    """Convert a normalized word into the tokens displayed on the board."""
    return tokenize_korean(value) if language == "ko" else list(normalize_english_word(value))
