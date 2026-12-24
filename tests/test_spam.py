from datetime import UTC, datetime, timedelta

import pytest

from uth_core.modules.spam import SpamState


@pytest.mark.parametrize(
    ("count", "spacing", "reason"), [(10, 1, "minute"), (50, 7, "hour"), (80, 80, "day")]
)
def test_windows(count: int, spacing: int, reason: str) -> None:
    state = SpamState()
    start = datetime(2026, 1, 1, tzinfo=UTC)
    for n in range(count):
        assert state.consume(start + timedelta(seconds=spacing * n)) == 0
    now = start + timedelta(seconds=spacing * count)
    assert state.consume(now) == 120
    assert state.reason == reason
    assert state.consume(now + timedelta(seconds=119)) == 1
    assert state.violations == 1
    assert state.consume(now + timedelta(seconds=120)) == (0 if reason == "minute" else 240)


def test_first_use_window() -> None:
    state = SpamState()
    now = datetime.now(UTC)
    for _ in range(10):
        assert state.consume(now) == 0
    assert state.consume(now + timedelta(seconds=60)) == 0
