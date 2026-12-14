"""UUIDv7 identifiers (RFC 9562 section 5.7, counter per section 6.2 Method 1)."""

import secrets
import threading
import time
import uuid
from collections.abc import Callable

_COUNTER_MAX = 0xFFF
_COUNTER_SEED_MAX = 0x7FF  # top bit clear leaves room to increment


def _system_ms() -> int:
    return time.time_ns() // 1_000_000


class UuidV7Generator:
    """Generates UUIDv7 values that are strictly increasing within one generator."""

    def __init__(self, now_ms: Callable[[], int] = _system_ms) -> None:
        self._now_ms = now_ms
        self._lock = threading.Lock()
        self._last_ms = 0
        self._counter = 0

    def __call__(self) -> uuid.UUID:
        with self._lock:
            ms = max(self._now_ms(), self._last_ms)
            if ms == self._last_ms:
                self._counter += 1
                if self._counter > _COUNTER_MAX:
                    ms += 1
                    self._counter = secrets.randbelow(_COUNTER_SEED_MAX + 1)
            else:
                self._counter = secrets.randbelow(_COUNTER_SEED_MAX + 1)
            self._last_ms = ms
            counter = self._counter
        rand_b = secrets.randbits(62)
        value = (ms << 80) | (0x7 << 76) | (counter << 64) | (0b10 << 62) | rand_b
        return uuid.UUID(int=value)


_default_generator = UuidV7Generator()


def new_id() -> uuid.UUID:
    """A new UUIDv7."""
    return _default_generator()


def uuid7_unix_ms(value: uuid.UUID) -> int:
    """The Unix millisecond timestamp stored in a UUIDv7."""
    return value.int >> 80
