from datetime import UTC, datetime, timedelta

from agentos.core.clock import SystemClock, utc_now


def test_utc_now_is_utc() -> None:
    assert utc_now().tzinfo is UTC


def test_system_clock_is_aware_and_current() -> None:
    now = SystemClock().now()
    assert now.tzinfo is not None
    assert abs(now - datetime.now(UTC)) < timedelta(seconds=1)
