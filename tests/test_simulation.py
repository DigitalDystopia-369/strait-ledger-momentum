"""Offline simulation harness for Strait Ledger Momentum.

Feeds synthetic price histories through the pure signal and risk functions and
checks that the strategy produces entries/exits as designed, deterministically.

Run: python -m unittest discover -s tests -v   (from the repository root)
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from strategy import risk, signals

TREND = [100.0 * (1.004 ** i) for i in range(60)]
FLAT = [100.0] * 60
DOWN = [100.0 * (0.995 ** i) for i in range(60)]


def make_prices():
    return {"SPY": TREND, "QQQ": TREND, "AAPL": FLAT, "MSFT": DOWN, "NVDA": DOWN}


class TestOfflineSimulation(unittest.TestCase):
    def test_trending_symbols_rank_first(self):
        prices = make_prices()
        ranked = []
        for sym, closes in prices.items():
            score = signals.momentum_score(closes, 10, 20) * signals.drawdown_guard(closes[-20:], 0.05, 0.20)
            ranked.append((score, sym))
        ranked.sort(key=lambda r: (-r[0], r[1]))
        self.assertEqual(ranked[0][1], "QQQ")
        self.assertGreater(ranked[0][0], 0.15)

    def test_position_sizing_is_bounded(self):
        equity = 100_000.0
        for sym, closes in make_prices().items():
            vol = signals.volatility(closes, 20)
            t = signals.position_target(1.0, vol, equity, closes[-1], max_weight=risk.MAX_SINGLE_WEIGHT)
            self.assertLessEqual(t, equity * risk.MAX_SINGLE_WEIGHT + 1e-9)
            self.assertGreaterEqual(t, 0.0)

    def test_gross_exposure_never_exceeds_cap(self):
        equity = 100_000.0
        gross = 0.0
        for _ in range(risk.MAX_NAMES):
            allowed = risk.allowed_notional(equity, gross, 100.0)
            notional = min(equity * risk.MAX_SINGLE_WEIGHT, allowed)
            gross += notional
        self.assertLessEqual(gross, equity * risk.MAX_GROSS_EXPOSURE + 1e-9)

    def test_deterministic(self):
        a = [signals.momentum_score(TREND, 10, 20) for _ in range(3)]
        b = [signals.momentum_score(TREND, 10, 20) for _ in range(3)]
        self.assertEqual(a, b)

    def test_stop_loss_on_down_trend(self):
        self.assertEqual(risk.should_exit(TREND[-1], DOWN[-1]), "stop_loss")


if __name__ == "__main__":
    unittest.main()
