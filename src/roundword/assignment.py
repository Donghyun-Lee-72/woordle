"""Uniform random assignment helpers for party seats."""

from __future__ import annotations

import random as random_module
from collections.abc import Callable


def random_derangement(size: int, random_value: Callable[[], float] | None = None) -> list[int]:
    """Return a uniformly sampled permutation without fixed points.

    Rejection sampling preserves uniformity over all valid derangements. It is
    efficient for the supported room sizes of two through nine players.
    """
    if size < 2:
        raise ValueError("두 명 이상이 필요합니다.")
    random_value = random_value or random_module.random
    source = list(range(size))

    for _ in range(10_000):
        shuffled = source.copy()
        for index in range(size - 1, 0, -1):
            swap_index = int(random_value() * (index + 1))
            shuffled[index], shuffled[swap_index] = shuffled[swap_index], shuffled[index]
        if all(value != index for index, value in enumerate(shuffled)):
            return shuffled
    raise RuntimeError("단어 배정을 만들지 못했습니다.")
