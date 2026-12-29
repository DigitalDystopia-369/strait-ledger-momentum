"""Unit tests for the regular-session guard in strategy/bot.py (no network)."""

from __future__ import annotations

import os
import sys
import unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from strategy import bot


class TestRegularSession(unittest.TestCase):
    def test_weekday_mid_session_is_open(self):
        # Monday 2026-12-28 15:00 UTC = 10:00 New York (EST)
        self.assertTrue(bot.in_regular_session(datetime(2026, 12, 28, 15, 0, tzinfo=timezone.utc)))

    def test_weekday_before_open_is_closed(self):
        self.assertFalse(bot.in_regular_session(datetime(2026, 12, 28, 14, 29, tzinfo=timezone.utc)))

    def test_weekday_at_open_is_open(self):
        self.assertTrue(bot.in_regular_session(datetime(2026, 12, 28, 14, 30, tzinfo=timezone.utc)))

    def test_weekday_after_close_is_closed(self):
        self.assertFalse(bot.in_regular_session(datetime(2026, 12, 28, 20, 46, tzinfo=timezone.utc)))

    def test_weekend_is_closed(self):
        self.assertFalse(bot.in_regular_session(datetime(2026, 12, 27, 16, 0, tzinfo=timezone.utc)))
        self.assertFalse(bot.in_regular_session(datetime(2026, 12, 26, 16, 0, tzinfo=timezone.utc)))


if __name__ == "__main__":
    unittest.main()
