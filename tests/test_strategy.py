"""Offline unit tests for the Strait Ledger Momentum signal library.

Run: python -m unittest discover -s tests -v   (from the repository root)
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from strategy import signals, risk


class TestSignals(unittest.TestCase):
    def test_ema_constant_series(self):
        self.assertAlmostEqual(signals.ema([5.0] * 10, 5), 5.0)

    def test_ema_trends_up(self):
        v = signals.ema([1, 2, 3, 4, 5, 6, 7, 8], 3)
        self.assertGreater(v, 6.0)
        self.assertLess(v, 8.0)

    def test_log_returns(self):
        r = signals.log_returns([10.0, 11.0, 12.1])
        self.assertEqual(len(r), 2)
        self.assertAlmostEqual(r[0], 0.0953101798, places=6)

    def test_volatility_constant_is_zero(self):
        self.assertAlmostEqual(signals.volatility([10.0] * 30, 20), 0.0, places=12)

    def test_volatility_positive_on_noisy_series(self):
        prices = [100, 101, 100, 102, 101, 103, 102, 104, 103, 105]
        v = signals.volatility(prices, 9)
        self.assertIsNotNone(v)
        self.assertGreater(v, 0.0)

    def test_momentum_positive_on_uptrend(self):
        prices = [100 + i for i in range(30)]
        self.assertGreater(signals.momentum_score(prices, 10, 20), 0.0)

    def test_momentum_negative_on_downtrend(self):
        prices = [130 - i for i in range(30)]
        self.assertLess(signals.momentum_score(prices, 10, 20), 0.0)

    def test_momentum_zero_when_short(self):
        self.assertEqual(signals.momentum_score([100, 101], 10, 20), 0.0)

    def test_drawdown(self):
        self.assertAlmostEqual(signals.drawdown([100, 120, 90, 130]), 0.25)

    def test_drawdown_guard_full_outside_drawdown(self):
        self.assertEqual(signals.drawdown_guard([100, 101, 102], 0.05, 0.12), 1.0)

    def test_drawdown_guard_zero_at_hard(self):
        self.assertEqual(signals.drawdown_guard([100, 80], 0.05, 0.12), 0.0)

    def test_drawdown_guard_fades_between(self):
        g = signals.drawdown_guard([100, 92], 0.05, 0.12)
        self.assertGreater(g, 0.0)
        self.assertLess(g, 1.0)

    def test_position_target_zero_below_min_score(self):
        self.assertEqual(signals.position_target(0.05, 0.20, 100000.0, 100.0), 0.0)

    def test_position_target_capped_by_max_weight(self):
        t = signals.position_target(5.0, 0.10, 100000.0, 100.0, max_weight=0.20)
        self.assertLessEqual(t, 20000.0)
        self.assertGreater(t, 0.0)

    def test_position_target_inverse_vol(self):
        hi = signals.position_target(1.0, 0.50, 100000.0, 100.0, max_weight=1.0, target_vol=0.25)
        lo = signals.position_target(1.0, 0.25, 100000.0, 100.0, max_weight=1.0, target_vol=0.25)
        self.assertLess(hi, lo)

    def test_position_target_invalid_price(self):
        self.assertEqual(signals.position_target(1.0, 0.2, 100000.0, 0.0), 0.0)


class TestRisk(unittest.TestCase):
    def test_allowed_notional_respects_gross_cap(self):
        a = risk.allowed_notional(100000.0, 0.0, 100.0)
        self.assertAlmostEqual(a, 100000.0 * risk.MAX_SINGLE_WEIGHT)
        b = risk.allowed_notional(100000.0, 85000.0, 100.0)
        self.assertAlmostEqual(b, 5000.0)
        c = risk.allowed_notional(100000.0, 95000.0, 100.0)
        self.assertEqual(c, 0.0)

    def test_tranche_notional_split(self):
        first = risk.tranche_notional(12000.0, 0)
        second = risk.tranche_notional(12000.0, 1)
        third = risk.tranche_notional(12000.0, 2)
        self.assertAlmostEqual(first + second, 12000.0)
        self.assertGreater(first, second)
        self.assertEqual(third, 0.0)

    def test_should_exit_stop_loss(self):
        self.assertEqual(risk.should_exit(100.0, 89.0), "stop_loss")

    def test_should_exit_take_profit(self):
        self.assertEqual(risk.should_exit(100.0, 130.0), "take_profit")

    def test_should_exit_hold(self):
        self.assertIsNone(risk.should_exit(100.0, 105.0))

    def test_clamp_weight(self):
        self.assertEqual(risk.clamp_weight(0.5), risk.MAX_SINGLE_WEIGHT)
        self.assertEqual(risk.clamp_weight(-0.1), 0.0)


if __name__ == "__main__":
    unittest.main()
