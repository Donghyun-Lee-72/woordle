import asyncio
import json
import sys
import types
from urllib.parse import parse_qs

import pytest

from roundword.dictionary import (
    DictionaryUnavailable,
    _exists_in_wiktionary,
    _has_exact_entry,
    _query_wiktionary_once,
    validate_dictionary_word,
)


def _entry(title: str, marker: str) -> dict[str, object]:
    return {
        "query": {
            "pages": [
                {
                    "title": title,
                    "revisions": [
                        {
                            "slots": {
                                "main": {
                                    "content": marker,
                                }
                            }
                        },
                    ],
                }
            ]
        }
    }


def test_exact_title_and_language_marker_are_both_required():
    assert _has_exact_entry(_entry("house", "==English=="), "house", "en")
    assert _has_exact_entry(_entry("house", "== English =="), "house", "en")
    assert _has_exact_entry(_entry("house", "==한국어=="), "house", "ko")
    assert _has_exact_entry(_entry("house", "== 한국어 =="), "house", "ko")
    assert not _has_exact_entry(_entry("house", "==한국어 =="), "house", "en")
    assert not _has_exact_entry(_entry("house", "===English==="), "house", "en")
    assert not _has_exact_entry(
        _entry("house", "The heading should be exact.\n==English== is not alone.\n"),
        "house",
        "en",
    )
    assert not _has_exact_entry(_entry("house", "==한국어==\nThis is a body line."), "house", "en")
    assert _has_exact_entry(_entry("house", "==  English   =="), "house", "en")
    assert not _has_exact_entry(_entry("House", "==English=="), "house", "en")
    assert not _has_exact_entry(
        {"query": {"pages": [{"title": "house", "missing": True}]}}, "house", "en"
    )


def test_missing_dictionary_word_uses_plain_language(monkeypatch):
    async def missing(_word, _language):
        return False

    monkeypatch.setattr("roundword.dictionary._exists_in_wiktionary", missing)
    with pytest.raises(ValueError, match="^사전에 없는 단어예요!$"):
        asyncio.run(validate_dictionary_word("zzzzz", "en", 5))


def _install_worker_fetch(monkeypatch, response):
    calls: list[tuple[str, object]] = []
    to_js_calls: list[tuple[object, dict[str, object]]] = []
    dict_converter_marker = object()

    class AbortSignal:
        @staticmethod
        def timeout(value):
            return {"timeout": value}

    class Object:
        fromEntries = dict_converter_marker

    async def fetch(url, options):
        calls.append((url, options))
        if isinstance(response, Exception):
            raise response
        return response

    def to_js(value, **kwargs):
        to_js_calls.append((value, kwargs))
        return value

    js = types.ModuleType("js")
    js.AbortSignal = AbortSignal
    js.Object = Object
    js.fetch = fetch
    ffi = types.ModuleType("pyodide.ffi")
    ffi.to_js = to_js
    monkeypatch.setitem(sys.modules, "js", js)
    monkeypatch.setitem(sys.modules, "pyodide", types.ModuleType("pyodide"))
    monkeypatch.setitem(sys.modules, "pyodide.ffi", ffi)
    return calls, to_js_calls, dict_converter_marker


class _Response:
    def __init__(self, ok: bool, text: str, status: int | None = None):
        self.ok = ok
        self.status = status
        self._text = text

    async def text(self):
        return self._text


def test_wiktionary_request_is_post_and_discloses_only_title_and_api_parameters(monkeypatch):
    calls, to_js_calls, dict_converter_marker = _install_worker_fetch(
        monkeypatch,
        _Response(
            True,
            json.dumps(_entry("house", "==English==")),
        ),
    )
    assert asyncio.run(_query_wiktionary_once("house", "en"))
    url, options = calls[0]
    assert url == "https://en.wiktionary.org/w/api.php"
    assert options["method"] == "POST"
    assert options["headers"]["user-agent"].startswith("RoundWord/")
    assert set(parse_qs(options["body"])) == {
        "action",
        "format",
        "formatversion",
        "titles",
        "prop",
        "rvprop",
        "rvslots",
        "rvlimit",
    }
    assert parse_qs(options["body"])["titles"] == ["house"]
    assert len(to_js_calls) == 2
    assert all(call[1].get("dict_converter") == dict_converter_marker for call in to_js_calls)


@pytest.mark.parametrize(
    "response", [_Response(False, "", 500), _Response(True, "not json", 200), TimeoutError()]
)
def test_timeout_5xx_and_invalid_json_are_dictionary_unavailable(monkeypatch, response):
    _install_worker_fetch(monkeypatch, response)
    with pytest.raises(DictionaryUnavailable):
        asyncio.run(_query_wiktionary_once("house", "en"))


def test_5xx_upstream_is_retried_once(monkeypatch):
    calls, _, _ = _install_worker_fetch(monkeypatch, _Response(False, "", 500))
    with pytest.raises(DictionaryUnavailable):
        asyncio.run(_exists_in_wiktionary("house", "en"))
    assert len(calls) == 2


def test_4xx_upstream_is_not_retried(monkeypatch):
    calls, _, _ = _install_worker_fetch(monkeypatch, _Response(False, "", 429))
    with pytest.raises(DictionaryUnavailable):
        asyncio.run(_exists_in_wiktionary("house", "en"))
    assert len(calls) == 1
