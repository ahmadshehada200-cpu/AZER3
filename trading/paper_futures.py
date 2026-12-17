#!/usr/bin/env python3
"""AZER3 Futures paper trader. Public market data only; never places orders."""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path

BASE = "https://fapi.binance.com"
STATE = Path.home() / ".azer" / "trading" / "paper_state.json"
SYMBOL = "BTCUSDT"
INTERVAL = "5m"
START_EQUITY = 10.0
RISK_FRACTION = 0.005
MAX_NOTIONAL_MULTIPLE = 1.0  # simulated exposure capped at 1x equity
FEE_RATE = 0.0005            # conservative estimate per side; verify current fees
POLL_SECONDS = 20


@dataclass
class Position:
    side: str
    qty: float
    entry: float
    stop: float
    target: float
    entry_fee: float
    opened_at: int


def get_klines(limit: int = 120):
    query = urllib.parse.urlencode(
        {"symbol": SYMBOL, "interval": INTERVAL, "limit": limit}
    )
    req = urllib.request.Request(
        f"{BASE}/fapi/v1/klines?{query}",
        headers={"User-Agent": "AZER3-PaperTrader/0.1"},
    )
    with urllib.request.urlopen(req, timeout=10) as response:
        rows = json.loads(response.read().decode("utf-8"))
    # Exclude the currently-forming candle.
    now_ms = int(time.time() * 1000)
    return [r for r in rows if int(r[6]) < now_ms]


def ema(values, period):
    alpha = 2 / (period + 1)
    result = values[0]
    out = []
    for value in values:
        result = alpha * value + (1 - alpha) * result
        out.append(result)
    return out


def atr(rows, period=14):
    trs = []
    previous_close = float(rows[0][4])
    for row in rows[1:]:
        high, low, close = float(row[2]), float(row[3]), float(row[4])
        trs.append(max(high - low, abs(high - previous_close), abs(low - previous_close)))
        previous_close = close
    return sum(trs[-period:]) / min(period, len(trs))


def load_state():
    STATE.parent.mkdir(parents=True, exist_ok=True)
    if STATE.exists():
        return json.loads(STATE.read_text())
    return {"equity": START_EQUITY, "position": None, "last_candle": 0, "trades": []}


def save_state(state):
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2))
    tmp.replace(STATE)


def close_position(state, price, candle_time, reason):
    raw = state["position"]
    pos = Position(**raw)
    direction = 1 if pos.side == "LONG" else -1
    gross = (price - pos.entry) * pos.qty * direction
    exit_fee = price * pos.qty * FEE_RATE
    net = gross - pos.entry_fee - exit_fee
    state["equity"] = round(state["equity"] + net, 8)
    state["trades"].append({
        "side": pos.side, "entry": pos.entry, "exit": price,
        "qty": pos.qty, "gross_pnl": round(gross, 8),
        "fees": round(pos.entry_fee + exit_fee, 8),
        "net_pnl": round(net, 8), "reason": reason,
        "opened_at": pos.opened_at, "closed_at": candle_time,
    })
    state["position"] = None
    print(f"PAPER CLOSE {pos.side} {reason} exit={price:.2f} net={net:.4f} equity={state['equity']:.4f}")


def process_candle(state, rows):
    candle = rows[-1]
    candle_time = int(candle[0])
    if candle_time <= state["last_candle"]:
        return
    state["last_candle"] = candle_time
    close = float(candle[4])
    high, low = float(candle[2]), float(candle[3])

    if state["position"]:
        pos = Position(**state["position"])
        # Conservative assumption: if stop and target both touch in one candle, stop wins.
        if pos.side == "LONG":
            if low <= pos.stop:
                close_position(state, pos.stop, candle_time, "STOP")
            elif high >= pos.target:
                close_position(state, pos.target, candle_time, "TARGET")
        else:
            if high >= pos.stop:
                close_position(state, pos.stop, candle_time, "STOP")
            elif low <= pos.target:
                close_position(state, pos.target, candle_time, "TARGET")
        return

    closes = [float(r[4]) for r in rows]
    fast, slow = ema(closes, 9), ema(closes, 21)
    if len(closes) < 30:
        return
    crossed_up = fast[-2] <= slow[-2] and fast[-1] > slow[-1]
    crossed_down = fast[-2] >= slow[-2] and fast[-1] < slow[-1]
    if not (crossed_up or crossed_down):
        return

    volatility = atr(rows)
    if volatility <= 0 or state["equity"] <= 0:
        return
    side = "LONG" if crossed_up else "SHORT"
    stop_distance = 1.5 * volatility
    risk_cash = state["equity"] * RISK_FRACTION
    qty = risk_cash / stop_distance
    qty = min(qty, (state["equity"] * MAX_NOTIONAL_MULTIPLE) / close)
    notional = qty * close
    if qty <= 0 or notional < 5:
        print(f"SKIP signal: simulated notional {notional:.4f} USDT below 5 USDT")
        return

    stop = close - stop_distance if side == "LONG" else close + stop_distance
    target = close + 2 * stop_distance if side == "LONG" else close - 2 * stop_distance
    entry_fee = notional * FEE_RATE
    state["position"] = asdict(Position(
        side=side, qty=qty, entry=close, stop=stop, target=target,
        entry_fee=entry_fee, opened_at=candle_time,
    ))
    print(f"PAPER OPEN {side} {SYMBOL} entry={close:.2f} stop={stop:.2f} "
          f"target={target:.2f} notional={notional:.2f} risk_budget={risk_cash:.4f}")


def main():
    print("AZER3 PAPER FUTURES ONLY — no API keys, no private endpoints, no orders.")
    print(f"Market={SYMBOL} timeframe={INTERVAL} paper_equity={START_EQUITY:.2f} "
          f"risk={RISK_FRACTION * 100:.2f}%")
    state = load_state()
    while True:
        try:
            rows = get_klines()
            if rows:
                process_candle(state, rows)
                save_state(state)
        except KeyboardInterrupt:
            save_state(state)
            print("Stopped. Paper state saved.")
            break
        except Exception as exc:
            print(f"Market data error: {type(exc).__name__}: {exc}")
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    main()
