"""A memoising decorator that is bounded by total size, not only by count.

`functools.lru_cache(maxsize=4096)` keeps up to 4096 results, and each key is a
whole source file (up to 1 MB). A long-running MCP server could therefore hold
gigabytes of old file contents alive. This cache also caps the combined size of
the keys, so memory use stays small however large the files are.
"""

from __future__ import annotations

import functools
import threading
from collections import OrderedDict
from collections.abc import Callable
from typing import Any, TypeVar, cast

F = TypeVar("F", bound=Callable[..., Any])

MAX_ENTRIES = 4096
MAX_CHARS = 16_000_000  # combined length of the cached sources, about 16 MB of text


def bounded(max_entries: int = MAX_ENTRIES, max_chars: int = MAX_CHARS) -> Callable[[F], F]:
    """Memoise a function whose first argument is the source text.

    The least recently used results are dropped when there are more than
    `max_entries`, or when the cached sources add up to more than `max_chars`
    characters. A single source longer than `max_chars` is not cached at all.
    Safe to call from several threads.
    """

    def decorate(function: F) -> F:
        results: OrderedDict[tuple, tuple[Any, int]] = OrderedDict()
        lock = threading.Lock()
        size = 0

        @functools.wraps(function)
        def wrapper(source: str, *rest: Any, **named: Any) -> Any:
            nonlocal size
            key = (source, *rest, *sorted(named.items()))
            with lock:
                if key in results:
                    results.move_to_end(key)
                    return results[key][0]
            value = function(source, *rest, **named)  # outside the lock: parsing can be slow
            weight = len(source)
            if weight <= max_chars:
                with lock:
                    if key not in results:
                        results[key] = (value, weight)
                        size += weight
                    while results and (len(results) > max_entries or size > max_chars):
                        size -= results.popitem(last=False)[1][1]
            return value

        def cache_clear() -> None:
            nonlocal size
            with lock:
                results.clear()
                size = 0

        def cache_info() -> tuple[int, int]:
            """(entries, combined length of the cached sources)"""
            with lock:
                return len(results), size

        wrapper.cache_clear = cache_clear  # type: ignore[attr-defined]
        wrapper.cache_info = cache_info  # type: ignore[attr-defined]
        return cast(F, wrapper)

    return decorate
