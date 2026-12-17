# AZER3 Futures Paper Trader (simulation only)

## Safety boundary
- Uses Binance USD-M Futures **public** klines endpoint only.
- Contains no API-key support and no private account endpoints.
- Does not submit, amend, or cancel orders.
- Starting simulated equity: 10 USDT.
- Risk budget: 0.5% of simulated equity per trade (0.05 USDT initially).
- Simulated notional exposure is capped at 1x equity; no leverage.
- EMA(9/21) cross is a starter strategy, not a profitability claim.
- Stop distance: 1.5 ATR; target: 2R.
- If stop and target are both touched in one candle, simulation assumes stop first.
- Estimated fees are illustrative only; update after checking the account's actual fee tier.
- Funding, slippage, liquidation mechanics, exchange filters, and latency are not yet modeled.

## Run in Termux
From the AZER3 repository root:
```sh
mkdir -p trading
python trading/paper_futures.py
```
Stop with Ctrl+C. State is stored at `~/.azer/trading/paper_state.json`.

## Before considering live trading
Run a long paper test, validate fills and exchange filters, model funding/slippage/fees,
add daily loss and drawdown circuit breakers, and perform code review. Live trading
must remain disabled until a separate explicit approval and safety review.
