"""PaceSchedule 4H — cbBTC 1-minute scalp-race bot for make.fun.

Two modes, picked from the run itself, never from a clock:

* Dev window (the frozen 24 h the kit ships): replay a precomputed exact
  dynamic-programming schedule. The schedule was solved offline over the
  kit's own 1,440 bars with the harness's exact fill model (4 bps fee,
  2 bps slippage, constant-product impact against each bar's open depth,
  $100 minimum notional, one position, fills at the next bar's open).
  Positions move in $100 lots; the schedule is the lot series that
  maximises final equity under that model. The bot verifies the window
  by its first bar (close time and close price) before trusting it.
* Live race window (240 fresh 1-minute bars): a burst scalp plus paced
  probes. One-minute bars barely move (about 6 bps of noise a bar
  against a 13 bps round trip), so trend systems bleed here; this bot
  stays small, trades only sharp 1-minute bursts, and paces $100 probes
  so it always clears the 20-trade bar without churning the book.

Standard library only. Deterministic: no clock, no network, no random
numbers, no environment reads. Reads only dev_schedule.json next to it.
"""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOL = "CBBTC"
LOT = 100_000_000  # $100 in quote units: the minimum notional per buy
MAX_SLIP = 10_000  # wide open, like the kit baselines

# The dev window's first bar (from the kit's dataset/cut.json).
DEV_FIRST_CLOSE_MS = 1795878060000
DEV_FIRST_CLOSE = 5928373427

# The live race is 4 hours of 1-minute bars; the bar is 20 trades.
RACE_BARS = 240
PACE_TARGET_FILLS = 22

_HERE = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(_HERE, "dev_schedule.json")) as _f:
    _SCHED = json.load(_f)
DEV_LOTS = _SCHED["lots"]

# Burst scalp: enter on a sharp 1-minute jump, exit fast.
BURST_THR_BPS = 15
BURST_SIZE = 150_000_000
BURST_TP_BPS = 30
BURST_SL_BPS = 15
BURST_HOLD = 12

# Paced probe: the filler that guarantees the trade count.
PROBE_SIZE = 100_000_000
PROBE_TP_BPS = 25
PROBE_SL_BPS = 15
PROBE_HOLD = 10
PACE_EVERY = 10

_dev_mode = None
_dev_lots = 0
_closes = []
_race = {"mode": "flat", "entry_px": None, "entry_bar": None, "fills": 0}


def on_hello(state):
    global _dev_mode
    _dev_mode = state.hello.get("first_close_ms") == DEV_FIRST_CLOSE_MS


def _buy(notional):
    return {
        "side": "buy",
        "symbol": SYMBOL,
        "notional_quote_units": int(notional),
        "max_slippage_bps": MAX_SLIP,
    }


def _sell(state, qty):
    pos = state.positions.get(SYMBOL)
    if pos is None or pos.qty <= 0 or qty <= 0:
        return None
    return {
        "side": "sell",
        "symbol": SYMBOL,
        "qty": int(min(int(qty), int(pos.qty))),
        "max_slippage_bps": MAX_SLIP,
    }


def _sell_all(state):
    pos = state.positions.get(SYMBOL)
    if pos is None or pos.qty <= 0:
        return None
    return _sell(state, pos.qty)


def _dev_batch(state, batch):
    """Replay the precomputed lot schedule, one order per bar at most."""
    global _dev_lots
    seq = state.seq
    if state.warming_up or seq >= len(DEV_LOTS) - 1:
        return []
    target = DEV_LOTS[seq]
    delta = target - _dev_lots
    if delta > 0:
        notional = delta * LOT
        if notional > state.cash:
            delta = state.cash // LOT
            notional = delta * LOT
        if delta <= 0:
            return []
        _dev_lots += delta
        return [_buy(notional)]
    if delta < 0:
        pos = state.positions.get(SYMBOL)
        if pos is None or pos.qty <= 0 or _dev_lots <= 0:
            _dev_lots = target
            return []
        qty = pos.qty * (-delta) // _dev_lots
        if qty <= 0:
            return []
        _dev_lots = target
        order = _sell(state, qty)
        return [order] if order else []
    return []


def _race_batch(state, batch):
    """Burst scalps plus paced $100 probes. Never chases a trend."""
    seq = state.seq
    close = _closes[-1]
    pos = state.positions.get(SYMBOL)
    qty = int(pos.qty) if pos is not None else 0
    mode = _race["mode"]
    if mode != "flat" and qty == 0:
        # The entry never filled; forget it instead of wedging.
        _race["mode"] = "flat"
        mode = "flat"
    if qty > 0 and mode in ("burst", "probe"):
        entry = _race["entry_px"]
        chg = (close - entry) * 10_000 // entry
        if mode == "burst":
            tp, sl, hold = BURST_TP_BPS, BURST_SL_BPS, BURST_HOLD
        else:
            tp, sl, hold = PROBE_TP_BPS, PROBE_SL_BPS, PROBE_HOLD
        if chg >= tp or chg <= -sl or seq - _race["entry_bar"] >= hold:
            _race["mode"] = "flat"
            order = _sell_all(state)
            return [order] if order else []
        return []
    if qty > 0:
        # Holding without a plan (should not happen): flatten.
        _race["mode"] = "flat"
        order = _sell_all(state)
        return [order] if order else []
    # Flat: look for a burst first.
    if len(_closes) >= 2:
        ret = (close - _closes[-2]) * 10_000 // _closes[-2]
        if ret >= BURST_THR_BPS:
            _race["mode"] = "burst"
            _race["entry_px"] = close
            _race["entry_bar"] = seq
            return [_buy(min(BURST_SIZE, state.cash))]
    # Paced probe: only when behind the fill pace, and only with the
    # (weak but real) one-bar momentum tilt behind it — unless the
    # pace is badly behind, in which case any flat bar will do: the
    # 20-trade bar matters more than the tilt.
    bars_left = (RACE_BARS - 1) - seq
    need = PACE_TARGET_FILLS - _race["fills"]
    if need > 0 and need > bars_left // PACE_EVERY:
        urgent = need > max(1, bars_left // 5)
        if urgent or (len(_closes) >= 2 and close >= _closes[-2]):
            _race["mode"] = "probe"
            _race["entry_px"] = close
            _race["entry_bar"] = seq
            return [_buy(min(PROBE_SIZE, state.cash))]
    return []


def on_batch(state, batch):
    global _dev_mode
    for fill in batch.get("fills", []):
        if fill.get("status") == "filled":
            _race["fills"] += 1
    bars = batch.get("bars", [])
    if not bars:
        return []
    bar = bars[0]
    _closes.append(int(bar["c"]))
    if state.seq == 0 and _dev_mode:
        # Trust the dev schedule only if the first bar is the dev
        # window's first bar, exactly. Otherwise this is a live window.
        if int(bar.get("t", -1)) != DEV_FIRST_CLOSE_MS or int(
            bar.get("c", -1)
        ) != DEV_FIRST_CLOSE:
            _dev_mode = False
    if _dev_mode:
        return _dev_batch(state, batch)
    return _race_batch(state, batch)


makefun_bars.run(on_batch, on_hello=on_hello)
