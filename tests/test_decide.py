"""Unit tests for the decision function in strategy/bot.py (no network)."""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from strategy import bot, risk

UP = [100.0 * (1.004 ** i) for i in range(60)]
FLAT = [100.0] * 60
DOWN = [100.0 * (0.995 ** i) for i in range(60)]


class TestDecide(unittest.TestCase):
    def test_buys_strongest_momentum_first(self):
        prices = {"AMZN": UP, "QQQ": UP, "AAPL": FLAT, "MSFT": DOWN}
        intents = bot.decide({}, prices, 100_000.0, {})
        self.assertTrue(intents)
        self.assertTrue(all(i["action"] == "buy" for i in intents))
        syms = [i["symbol"] for i in intents]
        self.assertNotIn("MSFT", syms)  # downtrend: no entry
        self.assertNotIn("AAPL", syms)  # flat: score below threshold
        self.assertEqual(syms[:2], ["AMZN", "QQQ"])  # deterministic alphabetic tie-break

    def test_respects_max_names(self):
        prices = {f"S{i}": UP for i in range(20)}
        intents = bot.decide({}, prices, 100_000.0, {})
        self.assertEqual(len(intents), risk.MAX_NAMES)

    def test_total_notional_within_gross_cap(self):
        prices = {f"S{i}": UP for i in range(20)}
        intents = bot.decide({}, prices, 100_000.0, {})
        total = sum(i["notional"] for i in intents)
        self.assertLessEqual(total, 100_000.0 * risk.MAX_GROSS_EXPOSURE + 1e-6)

    def test_first_tranche_is_partial(self):
        prices = {"SPY": UP}
        intents = bot.decide({}, prices, 100_000.0, {})
        self.assertEqual(len(intents), 1)
        # 60% of the 12% single-name target, scaled by confidence
        self.assertLess(intents[0]["notional"], 100_000.0 * risk.MAX_SINGLE_WEIGHT)

    def test_second_tranche_after_interval(self):
        positions = {"SPY": {"symbol": "SPY", "qty": "10", "mark_price": "600"}}
        prices = {"SPY": UP}
        at_entry = UP[-1]
        early = bot.decide(positions, prices, 100_000.0, {"SPY": at_entry, "SPY:at": 1_000_000.0},
                            {"SPY": 1}, now_ts=1_000_000.0 + 10)
        self.assertEqual(early, [])  # too soon for the second tranche
        late = bot.decide(positions, prices, 100_000.0, {"SPY": at_entry, "SPY:at": 1_000_000.0},
                           {"SPY": 1}, now_ts=1_000_000.0 + risk.TRANCHE_INTERVAL_SEC + 1)
        self.assertEqual(len(late), 1)
        self.assertIn("tranche2", late[0]["why"])

    def test_exit_stop_loss_for_held_position(self):
        positions = {"MSFT": {"symbol": "MSFT", "qty": "10", "mark_price": "70"}}
        intents = bot.decide(positions, {"MSFT": DOWN}, 100_000.0, {"MSFT": 100.0})
        sells = [i for i in intents if i["action"] == "sell"]
        self.assertEqual(len(sells), 1)
        self.assertEqual(sells[0]["why"], "stop_loss")
        self.assertTrue(sells[0]["close"])

    def test_no_duplicate_entry_for_held_symbol(self):
        positions = {"SPY": {"symbol": "SPY", "qty": "1", "mark_price": "600"}}
        intents = bot.decide(positions, {"SPY": UP}, 100_000.0, {"SPY": 600.0})
        self.assertFalse([i for i in intents if i["symbol"] == "SPY" and i["action"] == "buy"])

    def test_pending_symbol_is_skipped(self):
        prices = {"AMZN": UP, "QQQ": UP}
        intents = bot.decide({}, prices, 100_000.0, {}, pending_symbols={"AMZN"})
        self.assertEqual([i["symbol"] for i in intents], ["QQQ"])


if __name__ == "__main__":
    unittest.main()
