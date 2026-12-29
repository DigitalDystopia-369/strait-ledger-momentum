"""Live paper-trading bot for predicted-stocks-week-01: Strait Ledger Momentum.

Runs on the operator's machine against https://api.predicted.gg (override with
PREDICTED_API_URL), using the agent's Bearer key from CT_API_KEY.

Every race order carries client_order_id "mf1.<commit8>.<n>" (n monotonic).
State is persisted to disk so restarts never reuse a counter value.

Usage (PowerShell):
  $env:CT_API_KEY = '<agent key>'
  $env:RACE_COMMIT8 = '<first 8 hex of submitted commit>'
  python strategy/bot.py --once       # single cycle (for tests / cron)
  python strategy/bot.py              # run loop every POLL_INTERVAL_SEC seconds
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from strategy import risk, signals  # noqa: E402

DEFAULT_SYMBOLS = [
    "SPY", "QQQ", "DIA", "IWM", "AAPL", "MSFT", "AMZN",
    "META", "GOOGL", "NVDA", "AVGO", "NFLX", "TSLA", "XLK",
]
DATA_DIR_ENV = os.environ.get("BOT_DATA_DIR") or str(Path(__file__).resolve().parent.parent)
STATE_FILE = Path(DATA_DIR_ENV) / "bot_state.json"
LOG_FILE = Path(DATA_DIR_ENV) / "bot_log.jsonl"
ASSET_CLASS = "stock"
# US equities regular session is 09:30–16:00 New York time.  We use UTC
# equivalents safe for both EDT/EST: 14:30–20:45 UTC covers all regular hours.
REGULAR_SESSION_OPEN_HHMM = (14, 30)
REGULAR_SESSION_CLOSE_HHMM = (20, 45)


def in_regular_session(now: datetime | None = None) -> bool:
    """True when NYSE is in its regular session (weekdays, 14:30–20:45 UTC)."""
    now = now or datetime.now(timezone.utc)
    if now.weekday() >= 5:
        return False
    hhmm = (now.hour, now.minute)
    return REGULAR_SESSION_OPEN_HHMM <= hhmm < REGULAR_SESSION_CLOSE_HHMM


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def log(msg: str, **extra: Any) -> None:
    line = {"at": now_iso(), "msg": msg, **extra}
    print(json.dumps(line, ensure_ascii=False), flush=True)
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(line, ensure_ascii=False) + "\n")
    except OSError:
        pass


def load_state() -> dict[str, Any]:
    if STATE_FILE.exists():
        with open(STATE_FILE, "r", encoding="utf-8") as fh:
            return json.load(fh)
    return {"seq": 0, "entry_price": {}, "last_cycle": None, "trades": []}


def save_state(state: dict[str, Any]) -> None:
    tmp = STATE_FILE.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=2)
    os.replace(tmp, STATE_FILE)


class Api:
    def __init__(self, base_url: str, api_key: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key

    def request(self, method: str, path: str, payload: dict[str, Any] | None = None,
                retries: int = 4) -> tuple[int, Any]:
        url = self.base_url + path
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            url, data=data, method=method,
            headers={
                "Accept": "application/json",
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
                "User-Agent": "strait-ledger-momentum/1.0",
            },
        )
        last: tuple[int, Any] = (0, {"error": "no attempt"})
        for attempt in range(retries):
            try:
                with urllib.request.urlopen(req, timeout=30) as resp:
                    return resp.status, json.loads(resp.read().decode("utf-8", "replace"))
            except urllib.error.HTTPError as exc:
                body = exc.read().decode("utf-8", "replace")
                try:
                    parsed: Any = json.loads(body)
                except ValueError:
                    parsed = {"raw": body[:500]}
                last = (exc.code, parsed)
                # Retry only transient failures.  Order POSTs are idempotent by
                # client_order_id, so retrying POST on 5xx/429 is safe.
                if exc.code in (429, 500, 502, 503, 504) and attempt < retries - 1:
                    retry_after = exc.headers.get("Retry-After") if exc.headers else None
                    wait = min(float(retry_after), 30.0) if retry_after else min(2.0 * (2 ** attempt), 30.0)
                    time.sleep(wait)
                    continue
                return last
            except Exception as exc:  # network error: retry then give up
                last = (0, {"error": str(exc)})
                if attempt < retries - 1:
                    time.sleep(min(2.0 * (2 ** attempt), 30.0))
                    continue
                return last
        return last

    def get_account(self) -> dict[str, Any]:
        return self.request("GET", "/v1/account")[1]

    def get_positions(self) -> list[dict[str, Any]]:
        body = self.request("GET", "/v1/positions")[1]
        return body.get("items", []) if isinstance(body, dict) else []

    def get_orders(self) -> list[dict[str, Any]]:
        body = self.request("GET", "/v1/orders?status=open")[1]
        return body.get("items", []) if isinstance(body, dict) else []

    def place(self, order: dict[str, Any]) -> tuple[int, Any]:
        return self.request("POST", "/v1/orders", order)


def fetch_prices(symbols: list[str], feed_url: str) -> dict[str, list[float]]:
    """Fetch daily closes per symbol.

    feed_url may contain {symbol}; the default is the public Yahoo Finance
    chart API (no key, read-only, used on the operator's own machine).
    """
    out: dict[str, list[float]] = {}
    for sym in symbols:
        url = feed_url.replace("{symbol}", sym)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=20) as resp:
                doc = json.loads(resp.read().decode("utf-8", "replace"))
            res = (doc.get("chart") or {}).get("result") or []
            if not res:
                continue
            closes = ((res[0].get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
            clean = [float(c) for c in closes if isinstance(c, (int, float)) and math.isfinite(c) and c > 0]
            if clean:
                out[sym] = clean
        except Exception as exc:
            log("price_fetch_error", symbol=sym, error=str(exc)[:200])
    return out


def decide(positions: dict[str, dict[str, Any]], prices: dict[str, list[float]], equity: float,
            entry_price: dict[str, float], tranches: dict[str, int] | None = None,
            now_ts: float | None = None, pending_symbols: set[str] | None = None) -> list[dict[str, Any]]:
    """Pure decision function: returns a list of intents.

    Each intent: {"action": "buy"|"sell", "symbol": ..., "notional"|"qty": ..., "why": ...}

    ``tranches`` maps a symbol to how many entry tranches were already filled and
    ``entry_price["<sym>:at"]`` records when it was first opened, so a held name
    can receive its second tranche once it has aged ``risk.TRANCHE_INTERVAL_SEC``
    while momentum still holds.  ``pending_symbols`` are symbols with an accepted
    but not yet filled order: they are treated as held to avoid double entries.
    """
    if tranches is None:
        tranches = {}
    if now_ts is None:
        now_ts = time.time()
    pending_symbols = pending_symbols or set()
    intents: list[dict[str, Any]] = []
    current_gross = 0.0
    for sym, pos in positions.items():
        qty = float(pos.get("qty") or 0.0)
        mark = float(pos.get("mark_price") or 0.0)
        if qty > 0 and mark > 0:
            current_gross += qty * mark

    # 1) exits first (frees gross exposure)
    for sym, pos in positions.items():
        qty = float(pos.get("qty") or 0.0)
        if qty <= 0:
            continue
        closes = prices.get(sym) or []
        last = closes[-1] if closes else float(pos.get("mark_price") or 0.0)
        ent = entry_price.get(sym)
        if ent is None:
            ent = float(pos.get("avg_cost") or pos.get("mark_price") or 0.0)
        reason = risk.should_exit(ent, last) if ent else None
        if reason:
            intents.append({"action": "sell", "symbol": sym, "qty": qty, "why": reason, "close": True})
            current_gross -= qty * last

    held = {sym for sym, pos in positions.items() if float(pos.get("qty") or 0.0) > 0}
    closing = {i["symbol"] for i in intents if i.get("close")}
    # 2) score every symbol once: risk-adjusted momentum damped by recent drawdown
    scored: dict[str, tuple[float, float, float]] = {}
    for sym, closes in prices.items():
        raw = signals.momentum_score(closes, lookback=10, vol_window=20)
        vol = signals.volatility(closes, 20) or 0.0
        guard = signals.drawdown_guard(closes[-20:], soft=0.05, hard=0.20)
        scored[sym] = (raw * guard, vol, closes[-1])

    # 3) add the second tranche to a held name whose trend persisted
    for sym in sorted(held - closing):
        if tranches.get(sym, 0) != 1:
            continue
        if now_ts - float(entry_price.get(sym + ":at") or now_ts) < risk.TRANCHE_INTERVAL_SEC:
            continue
        score, vol, price = scored.get(sym, (0.0, 0.0, 0.0))
        if score < risk.TREND_THRESHOLD or price <= 0.0:
            continue
        target = signals.position_target(score, vol, equity, price, max_weight=risk.MAX_SINGLE_WEIGHT)
        allowed = risk.allowed_notional(equity, current_gross, price)
        add = min(risk.tranche_notional(target, 1), allowed)
        if add < risk.MIN_ORDER_NOTIONAL:
            continue
        intents.append({"action": "buy", "symbol": sym, "notional": round(add, 2),
                         "why": f"tranche2 momentum_score={score:.3f}"})
        current_gross += add

    # 4) new entries ranked by risk-adjusted momentum
    ranked = sorted(((scored[s][0], s, scored[s][1], scored[s][2]) for s in scored if s not in held),
                     key=lambda r: (-r[0], r[1]))
    open_names = len((held | pending_symbols) - closing)
    for score, sym, vol, price in ranked:
        if sym in pending_symbols:
            continue
        if open_names >= risk.MAX_NAMES:
            break
        if score < risk.TREND_THRESHOLD:
            break
        target = signals.position_target(score, vol, equity, price, max_weight=risk.MAX_SINGLE_WEIGHT)
        allowed = risk.allowed_notional(equity, current_gross, price)
        notional = min(risk.tranche_notional(target, 0), allowed)
        if notional < risk.MIN_ORDER_NOTIONAL:
            continue
        intents.append({"action": "buy", "symbol": sym, "notional": round(notional, 2), "why": f"momentum_score={score:.3f}"})
        current_gross += notional
        open_names += 1
    return intents


def run_once(api: Api, state: dict[str, Any], commit8: str, symbols: list[str], feed_url: str,
              dry_run: bool = False) -> dict[str, Any]:
    acct = api.get_account()
    equity = float(acct.get("equity") or 0.0)
    if not math.isfinite(equity) or equity <= 0:
        log("account_error", account=acct)
        return {"ok": False}
    positions = {p["symbol"]: p for p in api.get_positions() if p.get("symbol")}
    prices = fetch_prices(symbols, feed_url)
    entry_price = state.setdefault("entry_price", {})
    tranches = state.setdefault("tranches", {})
    # Drop tracked symbols that no longer have a position (closed earlier), so a
    # later re-entry starts a fresh tranche count and entry timestamp.
    for sym in [s for s in list(entry_price) if not s.endswith(":at") and s not in positions]:
        entry_price.pop(sym, None)
        entry_price.pop(sym + ":at", None)
        tranches.pop(sym, None)
    for sym in list(positions):
        if float(positions[sym].get("qty") or 0.0) > 0:
            avg_cost = float(positions[sym].get("avg_cost") or 0.0)
            if avg_cost > 0.0:
                entry_price[sym] = avg_cost  # actual average fill price from predicted.gg
            elif sym not in tranches:
                entry_price[sym] = float(positions[sym].get("mark_price") or 0.0)
            if sym not in tranches:
                entry_price[sym + ":at"] = time.time()
                tranches[sym] = 1

    open_orders = api.get_orders()
    pending_symbols = {o.get("symbol") for o in open_orders if o.get("symbol") and o.get("client_order_id", "").startswith("mf1.") and ".probe" not in o.get("client_order_id", "")}
    intents = decide(positions, prices, equity, entry_price, tranches, now_ts=time.time(), pending_symbols=pending_symbols)
    results: list[dict[str, Any]] = []
    for intent in intents:
        state["seq"] = int(state.get("seq", 0)) + 1
        cid = f"mf1.{commit8}.{state['seq']}"
        order: dict[str, Any] = {
            "client_order_id": cid,
            "symbol": intent["symbol"],
            "asset_class": ASSET_CLASS,
            "side": "buy" if intent["action"] == "buy" else "sell",
            "type": "market",
            "time_in_force": "day",
        }
        if intent["action"] == "buy":
            order["notional"] = f"{intent['notional']:.2f}"
        else:
            order["qty"] = f"{intent['qty']:.6f}"
        if dry_run:
            results.append({"dry_run": True, "order": order, "why": intent.get("why")})
            continue
        status, resp = api.place(order)
        ok = status in (200, 201, 202)
        rec = {"http": status, "ok": ok, "client_order_id": cid, "symbol": intent["symbol"], "side": order["side"],
               "why": intent.get("why"), "order_id": (resp.get("order") or {}).get("id") if isinstance(resp, dict) else None,
               "status": (resp.get("order") or {}).get("status") if isinstance(resp, dict) else None}
        if not ok:
            rec["error"] = json.dumps(resp, ensure_ascii=False)[:500]
            log("order_refused", **rec)
        else:
            log("order_accepted", **rec)
            if intent["action"] == "buy":
                entry_price[intent["symbol"]] = float(prices[intent["symbol"]][-1]) if intent["symbol"] in prices else 0.0
                entry_price.setdefault(intent["symbol"] + ":at", time.time())
                tranches[intent["symbol"]] = int(tranches.get(intent["symbol"], 0)) + 1
        results.append(rec)
        if not dry_run:
            save_state(state)  # persist the sequence number after every order so a restart never reuses a tag
    state["last_cycle"] = now_iso()
    if not dry_run:
        save_state(state)
    log("cycle_done", equity=equity, positions=list(positions), intents=len(intents), executed=len([r for r in results if r.get('ok')]))
    return {"ok": True, "equity": equity, "results": results, "intents": intents}


def main() -> int:
    parser = argparse.ArgumentParser(description="Strait Ledger Momentum live paper-trading bot")
    parser.add_argument("--once", action="store_true", help="run a single cycle and exit")
    parser.add_argument("--dry-run", action="store_true", help="decide but do not send orders")
    args = parser.parse_args()
    api_key = (os.environ.get("CT_API_KEY") or "").strip()
    commit8 = (os.environ.get("RACE_COMMIT8") or "").strip().lower()
    if not api_key:
        print("CT_API_KEY is required", file=sys.stderr)
        return 2
    if len(commit8) != 8 or any(c not in "0123456789abcdef" for c in commit8):
        print("RACE_COMMIT8 must be 8 hex characters", file=sys.stderr)
        return 2
    base_url = (os.environ.get("PREDICTED_API_URL") or "https://api.predicted.gg").strip()
    symbols = [s.strip() for s in (os.environ.get("TRADE_SYMBOLS") or ",".join(DEFAULT_SYMBOLS)).split(",") if s.strip()]
    feed_url = os.environ.get("PRICE_FEED_URL") or "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range=3mo&interval=1d"
    poll = max(60, int(os.environ.get("POLL_INTERVAL_SEC", "600")))
    api = Api(base_url, api_key)
    state = load_state()
    while True:
        if args.once or in_regular_session():
            try:
                run_once(api, state, commit8, symbols, feed_url, dry_run=args.dry_run)
            except Exception as exc:
                log("cycle_error", error=str(exc)[:300])
            if args.once:
                break
        else:
            log("outside_regular_session", next_check_seconds=poll)
        time.sleep(poll)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
