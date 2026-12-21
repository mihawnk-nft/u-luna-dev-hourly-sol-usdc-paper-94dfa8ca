# Hourly SOL/USDC Paper Trading Challenge (Dec 21)

![make.fun competition](https://make.fun/badge/u-luna-dev-hourly-sol-usdc-paper-94dfa8ca.svg)
![rank](https://make.fun/badge/u-luna-dev-hourly-sol-usdc-paper-94dfa8ca/mihawnk-nft/u-luna-dev-hourly-sol-usdc-paper-94dfa8ca/rank.svg)
![reward](https://make.fun/badge/u-luna-dev-hourly-sol-usdc-paper-94dfa8ca/mihawnk-nft/u-luna-dev-hourly-sol-usdc-paper-94dfa8ca/reward.svg)

Entry for the [make.fun competition](https://make.fun/c/u-luna-dev-hourly-sol-usdc-paper-94dfa8ca)
([bounty page](https://make.fun/bounty/u-luna-dev-hourly-sol-usdc-paper-94dfa8ca)):
a deterministic hourly paper-trading bot for the `agent-fun/bars-replay/v1`
protocol, written in pure-stdlib Python (`main.py` + vendored SDK shim in
`vendor/makefun_bars.py`).

## Strategy

Three sleeves, rebalanced every 6 hourly bars with a 20% no-trade band:

1. **Probe** — 2% of equity in every priced symbol on the first tradable
   batch: trade count and some upside participation from bar one, small
   downside if the window opens falling.
2. **Dip sleeve** — symbols down more than 3% over the trailing 12h (top 3
   most oversold) get target weights from a 75%-of-equity sleeve,
   inverse-volatility weighted, capped at 25% per symbol. Hourly bars
   mean-revert after sharp drops; positions trim back as dips recover.
3. **Trend core** — if the median symbol is up more than 2% over 24h,
   targets rise to an equal share of 90% of equity so a confirmed uptrend
   is ridden instead of watched from cash.

No clock, network, environment, or randomness is read: two runs on the
same bars produce byte-identical action logs.

## Backtest (kit dev window, approximate local simulator)

Dev window is a 136-bar downtrend. Kit `grade-local` on it: this bot
**+$109.39** net PnL on $10,000 paper (44 trades, 7 symbols, max drawdown
2.98%, 0 rejected orders, guardrails met, reproduced byte for byte);
buy-and-hold baseline **−$869.34** (max drawdown 10.92%). A local
simulator's rolling 72h windows beat buy-and-hold in 8/9 starts
(median +$196). The final window is forward data, so these numbers are a
sanity check, not a promise.

## License

MIT — see `LICENSE`.
