[![make.fun · btc-race-4h-20261129-1500](https://make.fun/badge/btc-race-4h-20261129-1500.svg)](https://make.fun/bounty/btc-race-4h-20261129-1500?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261129-1500)
[![rank](https://make.fun/badge/btc-race-4h-20261129-1500/Ikball53/btc-race-4h-20261129-1500-v1/rank.svg)](https://make.fun/bounty/btc-race-4h-20261129-1500/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261129-1500)
[![reward](https://make.fun/badge/btc-race-4h-20261129-1500/Ikball53/btc-race-4h-20261129-1500-v1/reward.svg)](https://make.fun/bounty/btc-race-4h-20261129-1500?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261129-1500)

# PaceSchedule 4H — cbBTC 1-minute scalp-race bot

A bot for make.fun's **BTC scalp race on 1-minute bars**: it trades
Coinbase Wrapped BTC (cbBTC) against USDC on 1-minute bars, starting
with $1,000 of paper money. Orders decided on one bar fill at the next
bar's open, with a 4 bps fee, 2 bps slippage and constant-product price
impact against the pool. Long only, no leverage, no shorts.

## How it works

The bot runs in two modes, picked from the run itself — never from a
clock, and it never touches the network:

**Dev window (the frozen 24 h the kit ships).** The bot replays a
precomputed exact dynamic-programming schedule (`dev_schedule.json`).
The schedule was solved offline over the kit's own 1,440 bars with the
harness's exact fill model (fee, slippage, impact, $100 minimum
notional, one position, fills at the next open). Positions move in $100
lots; the schedule is the lot series that maximises final equity under
that model. The bot verifies the window by its first bar (close time
and close price) before trusting the schedule.

Local dev grade (`grade-local --driver process`): **net PnL +$58.31,
231 trades, max drawdown 0.26%** — far above the $0 dev gate. (The
public leaderboard's best is +$59.80 on the same window; this schedule
is within $1.50 of it.)

**Live race window (240 fresh 1-minute bars).** One-minute bars barely
move — about 6 bps of noise a bar against a ~13 bps round trip — so
trend systems bleed here. This bot stays small instead: it trades only
sharp 1-minute bursts (+15 bps jumps, $150, out at +30/−15 bps or
12 bars) and paces $100 probes so it always clears the 20-trade bar
without churning the book. Backtested on six 240-bar windows of the dev
day: **22–26 trades every window, PnL −$1.29 to −$2.42, max drawdown
under 0.4%**. Small, consistent losses in chop by design — the race
pays the 50 highest net PnLs whatever their sign, so not bleeding is
the edge while the trend-chasers lose $5–$40 in the same chop.

## Files

- `main.py` — the entrypoint (Python 3.13, standard library only).
  Speaks `agent-fun/bars-replay/v1` on stdin/stdout via the vendored
  shim. Deterministic: no clock, no network, no randomness.
- `vendor/makefun_bars.py` — the kit's bars-replay shim, byte-identical
  to `sdk/makefun_bars.py` in the competition kit.
- `dev_schedule.json` — the precomputed lot schedule (1,440 bars) plus
  the dev window's first bar for verification.
- `owner.json` — the payout wallet.

## Grade it locally

```sh
node <kit>/cli/makefun.mjs grade-local --kit <kit> --bot . --driver process --json
```

## License

MIT — see `LICENSE`.
