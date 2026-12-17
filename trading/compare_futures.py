#!/usr/bin/env python3
"""AZER3 strategy comparison runner. Public historical data only; no orders."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from backtest_futures import (
    FEE_RATE,
    SLIPPAGE_RATE,
    get_klines,
    run_backtest,
)

SCENARIOS = [
    ("baseline_both", ("LONG", "SHORT"), None, FEE_RATE, SLIPPAGE_RATE),
    ("long_only", ("LONG",), None, FEE_RATE, SLIPPAGE_RATE),
    ("short_only", ("SHORT",), None, FEE_RATE, SLIPPAGE_RATE),
    ("ema50_trend", ("LONG", "SHORT"), 50, FEE_RATE, SLIPPAGE_RATE),
    ("ema200_trend", ("LONG", "SHORT"), 200, FEE_RATE, SLIPPAGE_RATE),
    ("baseline_no_costs", ("LONG", "SHORT"), None, 0.0, 0.0),
]


def main():
    parser = argparse.ArgumentParser(description="Compare AZER3 BTCUSDT 5m strategy variants")
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument(
        "--output",
        default=str(Path.home() / ".azer" / "trading" / "comparison_latest.json"),
    )
    args = parser.parse_args()
    if not 1 <= args.days <= 365:
        parser.error("--days must be between 1 and 365")

    print(f"AZER3 STRATEGY COMPARISON | BTCUSDT 5m | days={args.days}")
    print("ONE SHARED DATASET | PUBLIC DATA ONLY | NO API KEYS | NO ORDERS")
    rows = get_klines(args.days)
    print(f"Downloaded {len(rows)} closed candles.")
    results = []
    for name, sides, trend, fee, slip in SCENARIOS:
        report = run_backtest(
            rows,
            allowed_sides=sides,
            trend_period=trend,
            fee_rate=fee,
            slippage_rate=slip,
        )
        results.append({
            "scenario": name,
            "starting_equity": report["starting_equity"],
            "ending_equity": report["ending_equity"],
            "net_pnl": report["net_pnl"],
            "return_pct": report["return_pct"],
            "trades": report["trades"],
            "win_rate_pct": report["win_rate_pct"],
            "profit_factor": report["profit_factor"],
            "max_drawdown_pct": report["max_drawdown_pct"],
            "fees_and_slippage": report["fees_and_slippage"],
            "configuration": report["configuration"],
        })

    output = Path(args.output).expanduser()
    output.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "symbol": "BTCUSDT",
        "interval": "5m",
        "days_requested": args.days,
        "candles": len(rows),
        "scenarios": results,
        "warning": (
            "Exploratory comparison on one historical window. EMA filters are "
            "hypotheses, not validated improvements. No orders are sent."
        ),
    }
    output.write_text(json.dumps(payload, indent=2))
    print("\nSCENARIO             RETURN%    NET PNL   TRADES   WIN%    PF      MAX DD%")
    for r in results:
        pf = "n/a" if r["profit_factor"] is None else f'{r["profit_factor"]:.3f}'
        print(
            f'{r["scenario"]:<20} {r["return_pct"]:>7.2f} '
            f'{r["net_pnl"]:>9.4f} {r["trades"]:>8} '
            f'{r["win_rate_pct"]:>7.2f} {pf:>7} {r["max_drawdown_pct"]:>10.2f}'
        )
    print(f"REPORT: {output}")
    print("COMPARISON COMPLETE — NO LIVE TRADES")


if __name__ == "__main__":
    main()
