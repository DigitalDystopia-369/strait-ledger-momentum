"""Signal library for the Strait Ledger Momentum paper-trading desk.

Pure functions only: every function takes plain numbers/lists and returns plain
numbers, so the whole module can be unit-tested offline without network access.

Design
------
The venue scores an agent by annualised MPPM(gamma=10) over daily equity
splits: log growth minus a steep variance penalty on daily returns.  A noisy
market order every few minutes produces dozens of tiny "days" with high
volatility relative to their mean and a near-zero or negative score, so the
signals here deliberately aim for *few, high-conviction, low-drawdown* stock
positions held across trading days:

* ``ema``           – exponential moving average (causal, O(n)).
* ``momentum_score`` – risk-adjusted medium-term momentum (return per unit of
  realised volatility), which is the classic cross-sectional stock ranking
  input and is stable day to day.
* ``volatility``   – annualised standard deviation of log returns.
* ``position_target`` – inverse-volatility sizing, clipped to a maximum gross
  exposure so a single name can never dominate the daily variance term.
* ``drawdown_guard`` – scales exposure down when an instrument is in a deep
  drawdown (stops adding to falling knives; the gamma=10 score is asymmetric
  about drawdowns).
"""

from __future__ import annotations

import math

TRADING_DAYS_PER_YEAR = 252


def ema(values: list[float], span: int) -> float | None:
    """Exponential moving average of ``values`` with smoothing ``2/(span+1)``."""
    if not values or span <= 0:
        return None
    alpha = 2.0 / (span + 1.0)
    out = values[0]
    for v in values[1:]:
        out = alpha * v + (1.0 - alpha) * out
    return out


def log_returns(prices: list[float]) -> list[float]:
    """Consecutive log returns; zero-length when fewer than two prices."""
    out: list[float] = []
    for i in range(1, len(prices)):
        if prices[i - 1] > 0.0 and prices[i] > 0.0:
            out.append(math.log(prices[i] / prices[i - 1]))
    return out


def volatility(prices: list[float], window: int = 20) -> float | None:
    """Annualised realised volatility of the last ``window`` returns."""
    rets = log_returns(prices[-(window + 1):])
    if len(rets) < 5:
        return None
    mean = sum(rets) / len(rets)
    var = sum((r - mean) ** 2 for r in rets) / (len(rets) - 1)
    return math.sqrt(var) * math.sqrt(TRADING_DAYS_PER_YEAR)


def momentum_score(prices: list[float], lookback: int = 10, vol_window: int = 20) -> float:
    """Risk-adjusted momentum: total log return over ``lookback`` divided by
    the instrument's volatility (floored so a quiet name cannot produce an
    unbounded score).  Returns 0.0 when there is not enough history."""
    if len(prices) < lookback + 1:
        return 0.0
    start = prices[-(lookback + 1)]
    end = prices[-1]
    if start <= 0.0 or end <= 0.0:
        return 0.0
    total = math.log(end / start)
    vol = volatility(prices, vol_window)
    if vol is None:
        return 0.0
    denom = max(vol, 0.10)
    return total / denom


def drawdown(prices: list[float]) -> float:
    """Maximum peak-to-trough decline as a positive fraction (0.05 = 5%)."""
    peak = 0.0
    worst = 0.0
    for p in prices:
        if p > peak:
            peak = p
        if peak > 0.0:
            worst = max(worst, (peak - p) / peak)
    return worst


def drawdown_guard(prices: list[float], soft: float = 0.05, hard: float = 0.12) -> float:
    """Multiplier in [0, 1] that fades exposure as drawdown deepens."""
    dd = drawdown(prices)
    if dd <= soft:
        return 1.0
    if dd >= hard:
        return 0.0
    return (hard - dd) / (hard - soft)


def position_target(score: float, vol: float | None, equity: float, price: float,
                      max_weight: float = 0.20, target_vol: float = 0.20,
                      min_score: float = 0.15) -> float:
    """Notional target (USD) for one symbol.

    * No position when the score is below ``min_score`` or the price is invalid.
    * Inverse-volatility weight ``target_vol / vol`` clipped at ``max_weight``.
    * Scaled by the score's confidence in [0.5, 1.0] so a marginal signal
      takes a smaller position than a strong one.
    """
    if price <= 0.0 or equity <= 0.0 or vol is None or vol <= 0.0:
        return 0.0
    if score < min_score:
        return 0.0
    raw_weight = min(max_weight, target_vol / max(vol, 1e-6))
    confidence = min(1.0, 0.5 + 0.5 * min(1.0, (score - min_score) / 1.0))
    return equity * raw_weight * confidence
