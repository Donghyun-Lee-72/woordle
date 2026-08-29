"""Stateless production dictionary validation through Wikimedia Wiktionary."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlencode

from .hangul import normalize_word, tokenize_word

WIKTIONARY_TIMEOUT_MS = 4_000
WIKTIONARY_ATTEMPTS = 2
WIKTIONARY_USER_AGENT = "Woordle/0.1 dictionary-validation (https://woordle.donghyunlee.me)"
WIKTIONARY_HOSTS = {
    "ko": "https://ko.wiktionary.org/w/api.php",
    "en": "https://en.wiktionary.org/w/api.php",
}
# Exact level-2 heading markers for the supported language sections.
_LANGUAGE_MARKER_PATTERNS = {
    "ko": re.compile(r"(?m)^[ \t]*==\s*한국어\s*==[ \t]*$"),
    "en": re.compile(r"(?m)^[ \t]*==\s*English\s*==[ \t]*$"),
}

# These keep the checked-in local game usable without making a persistent cache.
KO_DEVELOPMENT_SEED = frozenset(
    {
        "값",
        "까치",
        "나무",
        "바다",
        "사과",
        "사랑",
        "친구",
        "학교",
        "구름",
        "하늘",
        "노래",
        "마음",
        "소리",
        "여름",
        "겨울",
        "왜",
    }
)
EN_DEVELOPMENT_SEED = frozenset(
    {
        "able",
        "acid",
        "also",
        "area",
        "army",
        "away",
        "baby",
        "back",
        "ball",
        "band",
        "bank",
        "base",
        "bear",
        "beat",
        "been",
        "bell",
        "best",
        "bird",
        "blue",
        "boat",
        "apple",
        "beach",
        "brain",
        "bread",
        "chair",
        "charm",
        "cloud",
        "dance",
        "dream",
        "earth",
        "flame",
        "grape",
        "green",
        "happy",
        "heart",
        "house",
        "light",
        "music",
        "night",
        "ocean",
        "party",
        "peach",
        "plant",
        "queen",
        "river",
        "smile",
        "sound",
        "stone",
        "table",
        "tiger",
        "water",
        "world",
        "animal",
        "bright",
        "castle",
        "circle",
        "coffee",
        "forest",
        "friend",
        "garden",
        "island",
        "little",
        "orange",
        "people",
        "planet",
        "silver",
        "summer",
        "window",
        "winter",
        "yellow",
    }
)


class DictionaryUnavailable(Exception):
    """Wiktionary could not give a trustworthy answer; clients should retry later."""


class _RetriableDictionaryUnavailable(DictionaryUnavailable):
    """Temporary upstream failure that may succeed on a retry."""


def _response_status(response: object) -> int | None:
    status = getattr(response, "status", None)
    return status if isinstance(status, int) else None


@dataclass(frozen=True, slots=True)
class ValidatedWord:
    """A normalized dictionary word ready for a room state transition."""

    word: str
    tokens: list[str]
    source: Literal["wiktionary", "development-seed"]


def _wiktionary_form(word: str) -> str:
    """The complete disclosure boundary: only title and Action API parameters."""
    return urlencode(
        {
            "action": "query",
            "format": "json",
            "formatversion": "2",
            "titles": word,
            "prop": "revisions",
            "rvprop": "content",
            "rvslots": "main",
            "rvlimit": "1",
        }
    )


def _has_exact_entry(payload: object, word: str, language: Literal["ko", "en"]) -> bool:
    """Require the exact title and literal top-level language marker, not a redirect."""
    if not isinstance(payload, dict):
        raise DictionaryUnavailable("Wiktionary returned an invalid response.")
    query = payload.get("query")
    pages = query.get("pages") if isinstance(query, dict) else None
    if not isinstance(pages, list) or len(pages) != 1 or not isinstance(pages[0], dict):
        raise DictionaryUnavailable("Wiktionary returned an invalid response.")
    page = pages[0]
    if page.get("missing") is True or page.get("title") != word:
        return False
    revisions = page.get("revisions")
    if not isinstance(revisions, list) or not revisions or not isinstance(revisions[0], dict):
        return False
    slots = revisions[0].get("slots")
    main = slots.get("main") if isinstance(slots, dict) else None
    content = main.get("content") if isinstance(main, dict) else None
    if not isinstance(content, str):
        raise DictionaryUnavailable("Wiktionary returned an invalid response.")
    return _LANGUAGE_MARKER_PATTERNS[language].search(content) is not None


async def _query_wiktionary_once(word: str, language: Literal["ko", "en"]) -> bool:
    """POST exactly one word to its language-specific public Wikimedia endpoint."""
    # Keep pure parsing/import tests runnable outside the Workers JavaScript runtime.
    from js import AbortSignal, Object, fetch
    from pyodide.ffi import to_js

    options = to_js(
        {
            "method": "POST",
            "headers": to_js(
                {
                    "content-type": "application/x-www-form-urlencoded",
                    "user-agent": WIKTIONARY_USER_AGENT,
                },
                dict_converter=Object.fromEntries,
            ),
            "body": _wiktionary_form(word),
            "signal": AbortSignal.timeout(WIKTIONARY_TIMEOUT_MS),
        },
        dict_converter=Object.fromEntries,
    )
    try:
        response = await fetch(WIKTIONARY_HOSTS[language], options)
    except Exception as error:
        raise _RetriableDictionaryUnavailable("Wiktionary is unavailable.") from error

    status = _response_status(response)
    if status is not None:
        if status >= 500:
            raise _RetriableDictionaryUnavailable("Wiktionary is unavailable.")
        if status >= 400:
            raise DictionaryUnavailable("Wiktionary is unavailable.")
    elif not getattr(response, "ok", True):
        raise DictionaryUnavailable("Wiktionary is unavailable.")

    try:
        payload = json.loads(await response.text())
    except (TypeError, ValueError, json.JSONDecodeError) as error:
        raise DictionaryUnavailable("Wiktionary returned invalid JSON.") from error
    return _has_exact_entry(payload, word, language)


async def _exists_in_wiktionary(word: str, language: Literal["ko", "en"]) -> bool:
    for attempt in range(WIKTIONARY_ATTEMPTS):
        try:
            return await _query_wiktionary_once(word, language)
        except _RetriableDictionaryUnavailable:
            if attempt + 1 == WIKTIONARY_ATTEMPTS:
                raise
    raise AssertionError("unreachable")


async def validate_dictionary_word(
    value: str, language: Literal["ko", "en"], expected_length: int
) -> ValidatedWord:
    """Normalize and length-check first, then use a deterministic seed or Wiktionary."""
    word = normalize_word(value, language)
    tokens = tokenize_word(word, language)
    if len(tokens) != expected_length:
        unit = "자모" if language == "ko" else "글자"
        raise ValueError(f"{expected_length}개 {unit}인 단어가 필요해요.")
    seed = KO_DEVELOPMENT_SEED if language == "ko" else EN_DEVELOPMENT_SEED
    if word in seed:
        return ValidatedWord(word, tokens, "development-seed")
    if not await _exists_in_wiktionary(word, language):
        raise ValueError("해당 언어의 Wiktionary 표제어가 아니에요.")
    return ValidatedWord(word, tokens, "wiktionary")
