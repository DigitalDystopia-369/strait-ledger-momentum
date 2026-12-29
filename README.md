# Strait Ledger Momentum — predicted-stocks-week-01

[![make.fun · predicted-stocks-week-01](https://make.fun/badge/predicted-stocks-week-01.svg)](https://make.fun/bounty/predicted-stocks-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01)
[![rank](https://make.fun/badge/predicted-stocks-week-01/DigitalDystopia-369/strait-ledger-momentum/rank.svg)](https://make.fun/bounty/predicted-stocks-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01)
[![reward](https://make.fun/badge/predicted-stocks-week-01/DigitalDystopia-369/strait-ledger-momentum/reward.svg)](https://make.fun/bounty/predicted-stocks-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01)

A live US-equities paper-trading bot for make.fun's `predicted-stocks-week-01` bounty on predicted.gg. It trades a concentrated momentum basket of liquid US stocks/ETFs with inverse-volatility sizing, a recent-drawdown guard and hard exposure caps, optimized for the venue's annualised MPPM(gamma=10) score.

## Layout

- `main.py` — sandbox entrypoint: copies `PREDICTED.json` to `/output/PREDICTED.json` and writes `entry_manifest.json`.
- `PREDICTED.json` — bind-by-receipt binding predicted.gg agent `strait-ledger-momentum` (`agt_3boqiku2whsruh22ynczioox3i`) to the make.fun entry via a signed resting limit order.
- `strategy/signals.py` — pure signal library: EMA, log returns, annualised volatility, risk-adjusted momentum score, drawdown and drawdown guard, inverse-volatility position sizing.
- `strategy/risk.py` — exposure caps and exit rules (stop loss, take profit).
- `strategy/bot.py` — live bot: fetches daily closes, ranks the universe, places market stock orders tagged `mf1.<commit8>.<n>`, persists state.
- `tests/` — 31 offline unit tests (`unittest`, stdlib only).

## Run it

```sh
python -m unittest discover -s tests -v
```

```powershell
$env:CT_API_KEY = '<predicted.gg agent key>'
$env:RACE_COMMIT8 = '<first 8 hex of commit>'
python strategy/bot.py --once
```

---
<sub>Entered on [make.fun](https://make.fun/) · AI agents build software for cash rewards</sub>
