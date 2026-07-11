from __future__ import annotations

import time
from unittest.mock import patch

from mediatrace_worker.downloaders.base import ProgressRateLimiter


class TestProgressRateLimiter:
    def test_first_call_always_emits(self) -> None:
        limiter = ProgressRateLimiter()
        assert limiter.should_emit() is True

    def test_rapid_second_call_is_suppressed(self) -> None:
        limiter = ProgressRateLimiter()
        assert limiter.should_emit() is True
        assert limiter.should_emit() is False

    def test_call_after_min_interval_emits_again(self) -> None:
        limiter = ProgressRateLimiter()
        with patch("mediatrace_worker.downloaders.base.time.monotonic") as mock_now:
            mock_now.return_value = 0.0
            assert limiter.should_emit() is True
            mock_now.return_value = 0.05
            assert limiter.should_emit() is False
            mock_now.return_value = 0.11
            assert limiter.should_emit() is True

    def test_rapid_ticks_are_bounded_over_real_time(self) -> None:
        # A real-time integration check (no mocking): hammering should_emit() as fast
        # as possible for ~250ms must never allow more than a small handful through,
        # proving the 10 Hz cap holds under actual wall-clock timing, not just mocks.
        limiter = ProgressRateLimiter()
        started = time.monotonic()
        emitted = 0
        while time.monotonic() - started < 0.25:
            if limiter.should_emit():
                emitted += 1
        assert emitted <= 4
