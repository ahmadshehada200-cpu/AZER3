#!/usr/bin/env python3
"""AZER3 historical Futures backtest. Public candles only; never places orders."""
from __future__ import annotations

import argparse
import json
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from pathlib import Path

BASE = "https://fapi.binance.com"
SYMBOL = "BTCUSDT"
INTERVAL = "5m"
START_EQUITY = 10.0
RISK_FRACTION = 0.005
MAX_NOTIONAL_MULTIPLE = 1.0
MIN_NOTIONAL = 5.0
FEE_RATE = 0.0005       # estimate per side; replace with account's actual fee tier
SLIPPAGE_RATE = 0.0002  # conservative illustrative estimate per fill
MAX_DAILY_LOSS_FRACTION = 0.02
PAGE_LIMIT = 1000


@dataclass
class Position:
    side: str
    qty: float
    entry: float
    stop: float
    target: float
    entry_fee: float
    opened_at: int


def get_klines(days: int = 30):
    """Download closed 5m candles, paging backwards from the requested window."""
    end_ms = int(time.time() * 1000)
    start_ms = end_ms - days * 24 * 60 * 60 * 1000
    rows = []
    cursor = start_ms
    while cursor < end_ms:
        query = urllib.parse.urlencode({
            "symbol": SYMBOL, "interval": INTERVAL, "startTime": cursor,
            "endTime": end_ms, "limit": PAGE_LIMIT,
        })
        req = urllib.request.Request(
            f"{BASE}/fapi/v1/klines?{query}",
            headers={"User-Agent": "AZER3-HistoricalBacktest/1.0"},
        )
        with urllib.request.urlopen(req, timeout=20) as response:
            batch = json.loads(response.read().decode("utf-8"))
        if not batch:
            break
        rows.extend(batch)
        next_cursor = int(batch[-1][0]) + 1
        if next_cursor <= cursor:
            break
        cursor = next_cursor
        if len(batch) < PAGE_LIMIT:
            break
        time.sleep(0.15)

    now_ms = int(time.time() * 1000)
    unique = {int(r[0]): r for r in rows if int(r[6]) < now_ms}
    return [unique[k] for k in sorted(unique)]


def ema(values, period):
    alpha = 2.0 / (period + 1)
    result = values[0]
    out = []
    for value in values:
        result = alpha * value + (1 - alpha) * result
        out.append(result)
    return out


def atr_values(rows, period=14):
    out = [None] * len(rows)
    trs = []
    previous_close = float(rows[0][4])
    for i, row in enumerate(rows[1:], start=1):
        high, low, close = float(row[2]), float(row[3]), float(row[4])
        trs.append(max(high - low, abs(high - previous_close), abs(low - previous_close)))
        previous_close = close
        if len(trs) >= period:
            out[i] = sum(trs[-period:]) / period
    return out


def day_key(timestamp_ms):
    return datetime.fromtimestamp(timestamp_ms / 1000, tz=timezone.utc).date().isoformat()


def adverse_fill(price, side, is_entry, slippage_rate=SLIPPAGE_RATE):
    # LONG entry / SHORT exit pay higher; SHORT entry / LONG exit receive lower.
    upward = (side == "LONG" and is_entry) or (side == "SHORT" and not is_entry)
    return price * (1 + slippage_rate if upward else 1 - slippage_rate)


def run_backtest(rows, allowed_sides=None, trend_period=None, fee_rate=FEE_RATE, slippage_rate=SLIPPAGE_RATE):
    if len(rows) < 40:
        raise ValueError(f"Need at least 40 closed candles; received {len(rows)}")

    closes = [float(r[4]) for r in rows]
    highs = [float(r[2]) for r in rows]
    lows = [float(r[3]) for r in rows]
    opens = [float(r[1]) for r in rows]
    fast, slow = ema(closes, 9), ema(closes, 21)
    atrs = atr_values(rows, 14)
    trend = ema(closes, trend_period) if trend_period else None
    allowed_sides = set(allowed_sides or ("LONG", "SHORT"))

    equity = START_EQUITY
    peak = equity
    max_drawdown = 0.0
    position = None
    trades = []
    daily_pnl = {}
    blocked_days = set()

    # Signal from candle i-1; enter at candle i open to avoid look-ahead bias.
    for i in range(30, len(rows)):
        ts = int(rows[i][0])
        day = day_key(ts)
        daily_pnl.setdefault(day, 0.0)

        if position is None:
            day_start_equity = max(0.01, equity - daily_pnl[day])
            if daily_pnl[day] <= -day_start_equity * MAX_DAILY_LOSS_FRACTION:
                blocked_days.add(day)
                continue
            prev = i - 1
            crossed_up = fast[prev - 1] <= slow[prev - 1] and fast[prev] > slow[prev]
            crossed_down = fast[prev - 1] >= slow[prev - 1] and fast[prev] < slow[prev]
            volatility = atrs[prev]
            if not (crossed_up or crossed_down) or not volatility or volatility <= 0:
                continue

            side = "LONG" if crossed_up else "SHORT"
            if side not in allowed_sides:
                continue
            if trend is not None:
                if side == "LONG" and closes[prev] <= trend[prev]:
                    continue
                if side == "SHORT" and closes[prev] >= trend[prev]:
                    continue
            raw_entry = opens[i]
            entry = adverse_fill(raw_entry, side, True, slippage_rate)
            stop_distance = 1.5 * volatility
            risk_cash = equity * RISK_FRACTION
            qty = min(risk_cash / stop_distance,
                      (equity * MAX_NOTIONAL_MULTIPLE) / entry)
            notional = qty * entry
            if qty <= 0 or notional < MIN_NOTIONAL:
                continue
            stop = entry - stop_distance if side == "LONG" else entry + stop_distance
            target = entry + 2 * stop_distance if side == "LONG" else entry - 2 * stop_distance
            position = Position(side, qty, entry, stop, target,
                                notional * fee_rate, ts)

        # Conservative intrabar assumption: if stop and target both touch, stop wins.
        pos = position
        exit_reason = None
        raw_exit = None
        if pos.side == "LONG":
            if lows[i] <= pos.stop:
                raw_exit, exit_reason = pos.stop, "STOP"
            elif highs[i] >= pos.target:
                raw_exit, exit_reason = pos.target, "TARGET"
        else:
            if highs[i] >= pos.stop:
                raw_exit, exit_reason = pos.stop, "STOP"
            elif lows[i] <= pos.target:
                raw_exit, exit_reason = pos.target, "TARGET"

        if exit_reason:
            exit_price = adverse_fill(raw_exit, pos.side, False, slippage_rate)
            direction = 1 if pos.side == "LONG" else -1
            gross = (exit_price - pos.entry) * pos.qty * direction
            exit_fee = exit_price * pos.qty * fee_rate
            fees = pos.entry_fee + exit_fee
            net = gross - fees
            equity = round(equity + net, 10)
            daily_pnl[day] += net
            trades.append({
                "side": pos.side, "entry": round(pos.entry, 4),
                "exit": round(exit_price, 4), "qty": round(pos.qty, 8),
                "gross_pnl": round(gross, 8), "fees": round(fees, 8),
                "net_pnl": round(net, 8), "reason": exit_reason,
                "opened_at": pos.opened_at, "closed_at": ts,
            })
            position = None
            peak = max(peak, equity)
            if peak > 0:
                max_drawdown = max(max_drawdown, (peak - equity) / peak)

    # Mark any remaining open trade to the last close; this is not an intrabar stop fill.
    if position is not None:
        pos = position
        exit_price = adverse_fill(closes[-1], pos.side, False, slippage_rate)
        direction = 1 if pos.side == "LONG" else -1
        gross = (exit_price - pos.entry) * pos.qty * direction
        exit_fee = exit_price * pos.qty * fee_rate
        fees = pos.entry_fee + exit_fee
        net = gross - fees
        equity = round(equity + net, 10)
        trades.append({
            "side": pos.side, "entry": round(pos.entry, 4),
            "exit": round(exit_price, 4), "qty": round(pos.qty, 8),
            "gross_pnl": round(gross, 8), "fees": round(fees, 8),
            "net_pnl": round(net, 8), "reason": "END_OF_DATA_MARK",
            "opened_at": pos.opened_at, "closed_at": int(rows[-1][0]),
        })
        peak = max(peak, equity)
        if peak > 0:
            max_drawdown = max(max_drawdown, (peak - equity) / peak)

    wins = sum(1 for t in trades if t["net_pnl"] > 0)
    losses = sum(1 for t in trades if t["net_pnl"] <= 0)
    total_net = equity - START_EQUITY
    gross_profit = sum(t["net_pnl"] for t in trades if t["net_pnl"] > 0)
    gross_loss = -sum(t["net_pnl"] for t in trades if t["net_pnl"] < 0)
    return {
        "symbol": SYMBOL, "interval": INTERVAL,
        "candles": len(rows), "start": int(rows[0][0]), "end": int(rows[-1][0]),
        "starting_equity": START_EQUITY, "ending_equity": round(equity, 8),
        "net_pnl": round(total_net, 8),
        "return_pct": round(total_net / START_EQUITY * 100, 4),
        "trades": len(trades), "wins": wins, "losses": losses,
        "win_rate_pct": round(wins / len(trades) * 100, 2) if trades else 0.0,
        "profit_factor": round(gross_profit / gross_loss, 4) if gross_loss else None,
        "max_drawdown_pct": round(max_drawdown * 100, 4),
        "fees_and_slippage": {
            "fee_rate_per_side": FEE_RATE,
            "slippage_rate_per_fill": slippage_rate,
        },
        "configuration": {"allowed_sides": sorted(allowed_sides), "trend_period": trend_period},
        "daily_loss_limit_pct": MAX_DAILY_LOSS_FRACTION * 100,
        "blocked_days": sorted(blocked_days),
        "trade_log": trades,
        "warning": "Historical simulation only; fees/slippage are estimates. No orders are sent.",
    }


def main():
    parser = argparse.ArgumentParser(description="AZER3 BTCUSDT 5m paper backtest")
    parser.add_argument("--days", type=int, default=30, help="history window (default: 30)")
    parser.add_argument("--output", default=str(Path.home() / ".azer" / "trading" / "backtest_latest.json"))
    args = parser.parse_args()
    if not 1 <= args.days <= 365:
        parser.error("--days must be between 1 and 365")

    print(f"AZER3 BACKTEST ONLY | {SYMBOL} {INTERVAL} | days={args.days}")
    print("PUBLIC HISTORICAL DATA ONLY — NO API KEYS — NO ORDERS")
    rows = get_klines(args.days)
    print(f"Downloaded {len(rows)} closed candles.")
    report = run_backtest(rows)
    output = Path(args.output).expanduser()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2))
    for key in ("starting_equity", "ending_equity", "net_pnl", "return_pct",
                "trades", "wins", "losses", "win_rate_pct",
                "profit_factor", "max_drawdown_pct"):
        print(f"{key}: {report[key]}")
    print(f"REPORT: {output}")
    print("BACKTEST COMPLETE — NO LIVE TRADES")


if __name__ == "__main__":
    main()
