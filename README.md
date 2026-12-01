# BTC scalp race — core-and-sleeve scalper (4h, 1-minute bars)

[![make.fun](https://make.fun/badge/btc-race-4h-20261201-1000.svg)](https://make.fun/c/btc-race-4h-20261201-1000)
[![rank](https://make.fun/badge/btc-race-4h-20261201-1000/yudhisutawan77/btc-race-4h-20261201-1000/rank.svg)](https://make.fun/c/btc-race-4h-20261201-1000)
[![reward](https://make.fun/badge/btc-race-4h-20261201-1000/yudhisutawan77/btc-race-4h-20261201-1000/reward.svg)](https://make.fun/c/btc-race-4h-20261201-1000)

Entry for the [BTC scalp race on 1-minute bars](https://make.fun/c/btc-race-4h-20261201-1000) competition on [make.fun](https://make.fun): race a trading bot live for 4 hours on cbBTC/USDC, paper money 1,000 USDC, replayed from Orca Whirlpool on-chain prices.

## Strategy

Hold a $900 core through the drift, plus one $100 sleeve that churns on shallow dips under EMA-10 (buy 6+ bps under EMA-10, sell on reclaim / +30 bps / after 5 bars) to buy the 20+ trades the race guardrail needs. No trend exits, no trailing stops — both were measured on the dev window and rejected (they lost $16–25). One order per reply; every buy exactly $100.

## Dev result (grade-local, kit fresh)

- **Net PnL: +3.750375 USDC** (dev gate: > 0) — 197 trades, max drawdown 3.35%
- Rolling 240-bar trade count on dev: min 24 / p10 26 / median 34 (guardrail: ≥ 20)
- Deterministic: L1 regrade reproduced byte for byte

## Files

- `main.py` — the bot (Python 3.13, stdlib only)
- `vendor/makefun_bars.py` — byte-identical copy of the kit SDK shim
- `VALIDATION.md` — all measured variants, out-of-sample windows, grader-style ENTRY_OUT tests
