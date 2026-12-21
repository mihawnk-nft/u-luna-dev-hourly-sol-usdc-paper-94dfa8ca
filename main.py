"""Hourly SOL/USDC paper-trading bot (agent-fun/bars-replay/v1), pure stdlib.

Strategy (deterministic, no clock / network / randomness):
  1. Probe sleeve: on the first tradable batch, buy 2% of equity in every
     priced symbol. This guarantees trade count, gives some upside
     participation from bar one, and keeps downside small if the window
     opens in a downtrend.
  2. Dip sleeve: every 6 bars, rank symbols by their 12h log return.
     Symbols down more than 3% over 12h (the top 3 most oversold) get a
     target weight from a 75%-of-equity sleeve, inverse-volatility
     weighted and capped at the 25% per-symbol weight cap. Hourly crypto
     bars mean-revert after sharp drops; on the kit's dev window the
     12h-return signal was negatively correlated with the next 6-24h.
     When the dip recovers, the target falls back and the position is
     trimmed at the next rebalance.
  3. Trend core: if the median symbol is up more than 2% over 24h, raise
     every symbol's target to an equal share of 90% of equity, so a
     confirmed uptrend is ridden near buy-and-hold exposure instead of
     sitting in cash.

Rebalances use a 20% no-trade band and a minimum trade size so fees
(10 bps + 5 bps slippage + pool impact) do not churn the account.
Sell proceeds never fund buys in the same reply (harness rule), so buys
are budgeted against cash on hand before sells.
"""

import math
import os
import statistics
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

PROBE_WEIGHT = 0.02        # per symbol, first tradable batch
DIP_LOOKBACK = 12          # hours
DIP_THRESHOLD = 0.03       # buy only if 12h log return < -3%
DIP_TOP_K = 3
DIP_SLEEVE = 0.75          # share of equity across dip names
CORE_EXPOSURE = 0.90       # equal-weight exposure in a confirmed uptrend
CORE_TREND_MIN = 0.02      # median 24h log return must exceed +2%
REBALANCE_EVERY = 6        # bars
NO_TRADE_BAND = 0.20       # relative deviation before trading
MAX_SLIPPAGE_BPS = 800

history = {}               # symbol -> list of closes (ints, price scale)
tradable_index = -1        # batches seen since warm-up ended, minus 1
probed = False


def log_return(closes, lookback):
    if len(closes) <= lookback or closes[-1 - lookback] <= 0:
        return None
    return math.log(closes[-1] / closes[-1 - lookback])


def hourly_vol(closes):
    rets = [
        math.log(closes[i] / closes[i - 1])
        for i in range(max(1, len(closes) - 24), len(closes))
        if closes[i - 1] > 0
    ]
    if len(rets) < 3:
        return 0.01
    return max(statistics.pstdev(rets), 0.003)


def target_weights(symbols):
    """Target weight per symbol from the dip sleeve + trend core + probe."""
    targets = {s: PROBE_WEIGHT for s in symbols}
    stats = {}
    for s in symbols:
        closes = history.get(s, [])
        mom12 = log_return(closes, DIP_LOOKBACK)
        mom24 = log_return(closes, min(24, len(closes) - 1)) if len(closes) > 1 else None
        if mom12 is not None:
            stats[s] = (mom12, mom24, hourly_vol(closes))
    if not stats:
        return targets

    # Trend core: broad 24h strength -> ride it near fully invested.
    mom24s = [v[1] for v in stats.values() if v[1] is not None]
    if mom24s and statistics.median(mom24s) > CORE_TREND_MIN:
        for s in symbols:
            targets[s] = max(targets[s], CORE_EXPOSURE / len(symbols))

    # Dip sleeve: most oversold names, only past the threshold.
    ranked = sorted(stats.items(), key=lambda kv: kv[1][0])
    chosen = [s for s, v in ranked[:DIP_TOP_K] if v[0] < -DIP_THRESHOLD]
    if chosen:
        inv_vol = {s: 1.0 / stats[s][2] for s in chosen}
        total = sum(inv_vol.values())
        for s in chosen:
            targets[s] = max(targets[s], min(0.25, DIP_SLEEVE * inv_vol[s] / total))

    total = sum(targets.values())
    if total > 0.98:
        for s in targets:
            targets[s] *= 0.98 / total
    return targets


def on_batch(state, batch):
    global tradable_index, probed
    for bar in batch["bars"]:
        history.setdefault(bar["symbol"], []).append(int(bar["c"]))
    if state.warming_up:
        return []
    tradable_index += 1

    symbols = [s["symbol"] for s in state.hello["symbols"] if state.close(s["symbol"]) is not None]
    if not symbols:
        return []
    equity = state.equity
    min_trade = max(int(state.hello["fees"]["min_notional_quote_units"]) * 10, equity // 200)

    if not probed:
        probed = True
        amount = int(equity * PROBE_WEIGHT)
        if amount < min_trade:
            return []
        return [
            {"side": "buy", "symbol": s, "notional_quote_units": amount,
             "max_slippage_bps": MAX_SLIPPAGE_BPS}
            for s in symbols
        ]

    if tradable_index < DIP_LOOKBACK or tradable_index % REBALANCE_EVERY != 0:
        return []

    targets = target_weights(symbols)
    orders = []
    # Sells first (they do not fund this reply's buys).
    for s in symbols:
        held = state.positions.get(s)
        if not held or held.qty <= 0:
            continue
        current = state.value(s, held.qty)
        target = targets[s] * equity
        if current > target * (1 + NO_TRADE_BAND) and current - target > min_trade:
            sell_qty = int(held.qty * (current - target) / current)
            if sell_qty > 0:
                orders.append({"side": "sell", "symbol": s, "qty": sell_qty,
                               "max_slippage_bps": MAX_SLIPPAGE_BPS})
    budget = state.cash
    for s in symbols:
        held = state.positions.get(s)
        current = state.value(s, held.qty) if held else 0
        target = targets[s] * equity
        if target > current * (1 + NO_TRADE_BAND) and target - current > min_trade:
            amount = int(min(target - current, budget * 0.99, state.weight_room(s)))
            if amount > min_trade:
                orders.append({"side": "buy", "symbol": s,
                               "notional_quote_units": amount,
                               "max_slippage_bps": MAX_SLIPPAGE_BPS})
                budget -= amount
    return orders[: state.hello["caps"]["max_orders_per_bar"]]


if __name__ == "__main__":
    makefun_bars.run(on_batch)
