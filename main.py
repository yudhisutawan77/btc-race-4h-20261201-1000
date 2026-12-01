"""Core-and-sleeve scalper for the 4-hour cbBTC race (agent-fun/bars-replay/v1).

One sentence: hold a $900 core through the drift and churn one $100
sleeve on shallow dips under EMA-10, so the book stays long while the
sleeve buys the 20+ trades the race guardrail needs.

Why this shape, from the dev window's own numbers (1,440 one-minute
bars, 24 h ending at the opening):
  - The window drifted +290 bps with 1-minute returns of ~7.5 bps SD.
    A $100 round trip costs ~14 bps (4 fee + 2 slippage + ~1 impact,
    each way), so no one-bar scalp can pay; the money is in holding
    through the drift. A plain buy-and-hold makes +$25.32 on dev but
    only 1 trade, and the race guardrail needs >= 20 trades.
  - Fast trend exits were measured and rejected: EMA-12/48 cross exits
    lost $16-25 on dev (buying strength, selling after the drop, then
    re-entering late), and trailing stops fired on noise. The core
    therefore never exits on a cross or a trail: it holds to the end.
  - Dip buys were measured too: a dip under EMA-10 recovers only
    ~+3 bps over the next 10 bars, so a sleeve cycle nets about
    -$0.20 after its ~14 bps of costs. The sleeve is priced as the
    cost of the trade count, not as a profit centre: ~90 cycles cost
    ~$19, the core's drift pays ~+$23, and the net stays clearly
    positive on dev (+$3.75) with 197 trades.
  - 240-bar rolling drifts on dev run from -210 to +291 bps (median
    +43), so a race window can fall. The core rides it out (max
    drawdown 3.35% on dev, far under the 25% guardrail); the sleeve
    keeps trading through it, so the count does not depend on the
    window's direction.

Rules, exactly (all decisions from closed bars + the reported account):
  - Track EMA-12 (fast), EMA-48 (slow) and EMA-10 (dip) of closes.
  - Core: step $100 slices in while the close holds above EMA-48,
    until the book holds $900; a $50 hysteresis band stops dip
    top-up churn, and sleeve exits that nibble the core get
    replenished while the trend is up. A core buy keeps $100 of cash
    reserved for the sleeve, so the sleeve is never starved.
  - Sleeve: one $100 slot. It buys when the close sits 6+ bps under
    EMA-10, and sells when the close reclaims EMA-10, when it sits
    30+ bps above its entry close, or after 5 bars held, whichever
    comes first. A sleeve sell is always at least $105 at the latest
    close (the $100 minimum notional), topping up from the core when
    the sleeve shrank; a sell that would empty the book sells all.
  - Quiet market: after 15 bars without a fill the dip threshold
    loosens to 3 bps, and after 25 bars a plain close above EMA-12
    also qualifies as a sleeve buy, so a dead market still trades.
  - At most one order per reply; every buy is exactly $100; every
    partial sell is sized above $100 at the latest close.
    max_slippage_bps 100. No clock, no environment, no randomness,
    no files while trading: the decision is a pure function of the
    closes and the account, so two runs on the same bars send the
    same orders.

After the harness sends done, the bot writes one deterministic
summary line (net PnL, trades, max drawdown) to the entry-output
path resolved as ENTRY_OUT, then MAKEFUN_OUTPUT_DIR, then
/output/entry.txt, then ./entry.txt. The write is best-effort and
can never fail the run: it happens after the protocol is over and
every failure is swallowed.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOL = "CBBTC"
MAX_SLIP_BPS = 100

# --- tunables (chosen on the dev window's plateau, see VALIDATION.md) ---
FAST_SPAN = 12          # fast EMA span, in bars
SLOW_SPAN = 48          # slow EMA span, in bars
DIP_SPAN = 10           # dip EMA span, in bars
SETUP_BARS = 25         # bars of history before the first order
SLICE_UNITS = 100_000_000        # $100 per slice, the minimum buy
CORE_TARGET_UNITS = 900_000_000  # build the core to $900
CORE_BAND_UNITS = 50_000_000     # hysteresis band under the target
SLEEVE_UNITS = 100_000_000       # $100 per sleeve cycle
SLEEVE_DIP_BPS = 6               # sleeve buys this far under EMA-10
SLEEVE_TAKE_BPS = 30             # sleeve sells this far above its entry
SLEEVE_MAX_HOLD = 5              # sleeve sells after this many bars held
SLEEVE_COOLDOWN = 3              # bars between sleeve cycles
SLEEVE_EXIT_MIN_UNITS = 105_000_000  # a sleeve sell is never under $105
QUIET_LOOSEN_BARS = 15           # loosen the dip threshold after this long
QUIET_DIP_BPS = 3                # loosened dip threshold
QUIET_PROBE_BARS = 25            # allow a momentum probe after this long


class _Ema:
    """One exponential moving average over closes, seeded by its first span."""

    def __init__(self, span):
        self.span = span
        self._warm = []
        self.value = None

    def push(self, close):
        if self.value is not None:
            self.value += (2.0 / (self.span + 1.0)) * (close - self.value)
            return
        self._warm.append(close)
        if len(self._warm) == self.span:
            self.value = sum(self._warm) / float(self.span)


_fast = _Ema(FAST_SPAN)
_slow = _Ema(SLOW_SPAN)
_dip = _Ema(DIP_SPAN)
_bars_seen = 0
_filled_trades = 0   # filled orders this run (the final flatten excluded)
_quiet_bars = 0      # bars since our last filled order
_last_sleeve_bar = -10 ** 9  # bar the last sleeve cycle ended
_peak_equity = 1000000000  # peak equity in quote units, for max drawdown
_max_dd_bps = 0
_pending = None      # {"cid": str, "kind": "core"|"sleeve"|"exit"}
_sleeve = None       # {"cid", "qty", "entry", "held"} for the live sleeve


def _send(state, order, kind):
    """Attach a fresh client id, remember the outstanding order, return it."""
    global _pending
    cid = state.client_id()
    _pending = {"cid": cid, "kind": kind}
    order["client_id"] = cid
    return [order]


def _buy_slice(state, kind):
    if state.cash < SLICE_UNITS:
        return []
    return _send(state, {"side": "buy", "symbol": SYMBOL,
                         "notional_quote_units": SLICE_UNITS,
                         "max_slippage_bps": MAX_SLIP_BPS}, kind)


def _sell_qty(state, quote_units):
    """Quantity of the symbol worth quote_units at the latest close."""
    close = state.close(SYMBOL)
    info = state.symbols.get(SYMBOL)
    if close is None or info is None or close == 0:
        return 0
    scale = 10 ** (info["qty_scale"] + info["price_scale"])
    return (quote_units * scale) // (close * 10 ** state.hello["capital"]["quote_scale"])


def _on_batch(state, batch):
    global _bars_seen, _filled_trades, _quiet_bars, _last_sleeve_bar
    global _peak_equity, _max_dd_bps, _pending, _sleeve

    _quiet_bars += 1

    # --- resolve the order sent on the previous batch from its fill ---
    if _pending is not None:
        for fill in batch.get("fills", []):
            if fill.get("client_id") == _pending["cid"]:
                if fill.get("status") == "filled":
                    _filled_trades += 1
                    _quiet_bars = 0
                    if _pending["kind"] == "sleeve" and _sleeve is not None:
                        _sleeve["qty"] = int(fill["qty"])
                else:
                    # Rejected: free the sleeve slot instead of waiting
                    # forever on a fill that will never arrive.
                    if _pending["kind"] == "sleeve":
                        _sleeve = None
                _pending = None
                break
        if _pending is not None:
            return []  # one order outstanding: wait for its fill

    # --- track peak equity for the summary line ---
    if state.equity > _peak_equity:
        _peak_equity = state.equity
    dd = (_peak_equity - state.equity) * 10000 // _peak_equity if _peak_equity else 0
    if dd > _max_dd_bps:
        _max_dd_bps = dd

    bar = None
    for b in batch.get("bars", []):
        if b.get("symbol") == SYMBOL:
            bar = b
            break
    if bar is None:
        return []
    if state.warming_up:
        return []

    close = float(int(bar["c"]))
    _fast.push(close)
    _slow.push(close)
    _dip.push(close)
    _bars_seen += 1
    if (_bars_seen < SETUP_BARS or _fast.value is None
            or _slow.value is None or _dip.value is None):
        return []

    held = state.positions.get(SYMBOL)
    if held is not None and int(held.qty) <= 0:
        # A dust position (zero quantity, e.g. rounding residue) is flat:
        # never decide a sell on it, or the bot waits on a fill that can
        # never come and stops trading for the rest of the window.
        held = None
    value = state.value(SYMBOL, held.qty) if held is not None else 0

    # --- sleeve exit first: it owns its own quantity ---
    if _sleeve is not None and held is not None:
        _sleeve["held"] += 1
        sleeve_ret = ((close - _sleeve["entry"]) / _sleeve["entry"]) * 10000
        reclaimed = close >= _dip.value
        if (reclaimed or sleeve_ret >= SLEEVE_TAKE_BPS
                or _sleeve["held"] >= SLEEVE_MAX_HOLD):
            sleeve_qty = _sleeve["qty"]
            sleeve_value = state.value(SYMBOL, sleeve_qty)
            _sleeve = None
            _last_sleeve_bar = _bars_seen
            # A partial sell must stay above the $100 minimum notional,
            # so the exit tops the sale up to $105 when the sleeve shrank.
            sell_units = sleeve_value
            if sell_units < SLEEVE_EXIT_MIN_UNITS:
                sell_units = SLEEVE_EXIT_MIN_UNITS
            if sell_units >= value:
                # Would empty the book: sell everything instead.
                return _send(state, {"side": "sell", "symbol": SYMBOL,
                                     "qty": int(held.qty),
                                     "max_slippage_bps": MAX_SLIP_BPS}, "exit")
            qty = _sell_qty(state, sell_units)
            if 0 < qty < held.qty:
                return _send(state, {"side": "sell", "symbol": SYMBOL,
                                     "qty": int(qty),
                                     "max_slippage_bps": MAX_SLIP_BPS}, "exit")
            return []

    # --- core build: step $100 slices in while the close holds above
    # EMA-48, until the book holds $900; the band stops dip top-up
    # churn, and the sleeve's $100 stays reserved in cash. ---
    if (value < CORE_TARGET_UNITS - CORE_BAND_UNITS
            and close > _slow.value
            and state.cash >= SLICE_UNITS + SLEEVE_UNITS):
        return _buy_slice(state, "core")

    # --- sleeve buy on a dip under EMA-10 ---
    dip_bps = (close - _dip.value) / _dip.value * 10000
    dip_limit = SLEEVE_DIP_BPS
    probe = False
    if _quiet_bars >= QUIET_LOOSEN_BARS:
        dip_limit = QUIET_DIP_BPS
    if _quiet_bars >= QUIET_PROBE_BARS:
        probe = True
    if (_sleeve is None
            and _bars_seen - _last_sleeve_bar >= SLEEVE_COOLDOWN
            and state.cash >= SLEEVE_UNITS
            and (dip_bps <= -dip_limit or (probe and close > _fast.value))):
        order = _buy_slice(state, "sleeve")
        if order:
            _sleeve = {"cid": _pending["cid"], "qty": 0,
                       "entry": close, "held": 0}
        return order

    return []


def _on_done(state, done):
    _write_summary(state)


def _resolve_output_path():
    """ENTRY_OUT (file or dir) -> MAKEFUN_OUTPUT_DIR -> /output/entry.txt -> ./entry.txt."""
    entry_out = os.environ.get("ENTRY_OUT", "")
    if entry_out:
        if entry_out.endswith(os.sep):
            return os.path.join(entry_out, "entry.txt")
        return entry_out
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "")
    if out_dir:
        return os.path.join(out_dir, "entry.txt")
    return "/output/entry.txt"


def _write_summary(state):
    """One deterministic summary line; best-effort, never fails the run."""
    try:
        pnl_units = int(state.cash) - 1000000000
        sign = "+" if pnl_units >= 0 else "-"
        line = ("btc-race-4h-20261201-1000 pnl_usdc=%s%d.%06d trades=%d "
                "maxdd_bps=%d\n" % (sign, abs(pnl_units) // 1000000,
                                    abs(pnl_units) % 1000000,
                                    _filled_trades, _max_dd_bps))
        candidates = [_resolve_output_path(), "/output/entry.txt", "entry.txt"]
        seen = set()
        for path in candidates:
            if path in seen:
                continue
            seen.add(path)
            try:
                parent = os.path.dirname(os.path.abspath(path))
                if parent:
                    os.makedirs(parent, exist_ok=True)
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(line)
                return
            except Exception:
                continue
    except Exception:
        pass


def main():
    result = makefun_bars.run(_on_batch, on_done=_on_done)
    return result


if __name__ == "__main__":
    main()
