import uuid

from agentos.core.ids import UuidV7Generator, new_id, uuid7_unix_ms


def test_version_and_variant() -> None:
    u = new_id()
    assert u.version == 7
    assert u.variant == uuid.RFC_4122


def test_strictly_increasing_within_one_millisecond() -> None:
    gen = UuidV7Generator(now_ms=lambda: 1_765_000_000_000)
    ids = [gen() for _ in range(10_000)]
    assert ids == sorted(ids)
    assert len(set(ids)) == 10_000


def test_timestamp_round_trip() -> None:
    gen = UuidV7Generator(now_ms=lambda: 1_765_000_000_123)
    assert uuid7_unix_ms(gen()) == 1_765_000_000_123


def test_clock_going_backwards_still_increases() -> None:
    times = iter([2_000, 1_000, 1_000])
    gen = UuidV7Generator(now_ms=lambda: next(times))
    a, b, c = gen(), gen(), gen()
    assert a < b < c
