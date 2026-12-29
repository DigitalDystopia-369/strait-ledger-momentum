"""Risk controls for the Strait Ledger Momentum desk.

All functions are pure and unit-tested offline.
"""

from __future__ import annotations

MAX_GROSS_EXPOSURE = 0.90      # never more than 90% of equity at risk
MAX_SINGLE_WEIGHT = 0.12       # at most 12% of equity in one name
MAX_NAMES = 10                 # at most ten concurrent positions
MIN_ORDER_NOTIONAL = 500.0     # skip dust orders (they only add fee noise)
TREND_THRESHOLD = 0.10         # minimum risk-adjusted momentum to open or add
STOP_LOSS_DRAWDOWN = 0.10      # exit a name after a 10% drawdown from entry
TAKE_PROFIT_GAIN = 0.25        # trim a name after a 25% gain from entry
TRANCHE_COUNT = 2              # each entry is built in two tranches
FIRST_TRANCHE_SHARE = 0.60     # 60% at entry, the rest once momentum persists
TRANCHE_INTERVAL_SEC = 2700    # wait 45 minutes before adding the second tranche


def tranche_notional(target: float, placed: int) -> float:
    """Notional of the next tranche for a name that already has ``placed`` tranches."""
    if placed <= 0:
        return target * FIRST_TRANCHE_SHARE
    if placed == 1:
        return target * (1.0 - FIRST_TRANCHE_SHARE)
    return 0.0


def allowed_notional(equity: float, current_gross: float, price: float,
                       max_weight: float = MAX_SINGLE_WEIGHT) -> float:
    """How much new notional may be opened right now (>= 0)."""
    if equity <= 0.0 or price <= 0.0:
        return 0.0
    headroom = equity * MAX_GROSS_EXPOSURE - current_gross
    per_name = equity * max_weight
    return max(0.0, min(headroom, per_name))


def should_exit(entry_price: float, last_price: float) -> str | None:
    """Return a reason string when an open long should be closed."""
    if entry_price <= 0.0 or last_price <= 0.0:
        return None
    gain = last_price / entry_price - 1.0
    if gain <= -STOP_LOSS_DRAWDOWN:
        return "stop_loss"
    if gain >= TAKE_PROFIT_GAIN:
        return "take_profit"
    return None


def clamp_weight(weight: float) -> float:
    return max(0.0, min(MAX_SINGLE_WEIGHT, weight))
