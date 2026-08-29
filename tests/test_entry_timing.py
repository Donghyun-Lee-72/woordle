"""Request validation ordering tests for timed guesses."""

import asyncio

import pytest

from roundword.action_validation import validate_action_input


def test_invalid_elapsed_skips_dictionary_validation():
    calls = 0

    async def dictionary_validator(word, language, token_length):
        nonlocal calls
        calls += 1
        raise AssertionError("dictionary validation must not run")

    room = {
        "phase": "playing",
        "config": {"language": "en", "tokenLength": 5},
    }

    async def validate():
        await validate_action_input({"word": "apple"}, room, "guess", dictionary_validator)

    with pytest.raises(ValueError, match="elapsedMs"):
        asyncio.run(validate())

    assert calls == 0
