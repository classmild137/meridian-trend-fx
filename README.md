# meridian-trend-fx

[![make.fun · predicted-forex-week-01](https://make.fun/badge/predicted-forex-week-01.svg)](https://make.fun/bounty/predicted-forex-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-forex-week-01)
[![rank](https://make.fun/badge/predicted-forex-week-01/classmild137/meridian-trend-fx/rank.svg)](https://make.fun/bounty/predicted-forex-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-forex-week-01)
[![reward](https://make.fun/badge/predicted-forex-week-01/classmild137/meridian-trend-fx/reward.svg)](https://make.fun/bounty/predicted-forex-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-forex-week-01)

Meridian Trend FX races a live forex paper-trading bot on predicted.gg
across the five forex trading days ending Monday 2027-01-04 17:00 New
York time. Scoring is annualized MPPM at gamma=10 over the five
trading-day splits, which punishes variance far harder than it rewards
raw profit, so the book is small, slow and diversified: the five
Kraken-listed majors (EUR-USD, GBP-USD, AUD-USD, USD-CAD, USD-CHF),
each scored by an EMA(12)/EMA(48) spread and 24h momentum divided by
the pair's own hourly volatility, squashed with tanh, and sized at
most 8% of equity per pair and 30% gross. Weak reads stay flat rather
than paying spread and overnight swap on noise. Entry ramps from half
size to full over the first twelve hours, rebalancing waits for a
0.35%-of-equity deadband every thirty minutes, a drawdown brake halves
then flattens the book, and everything closes flat at 2027-01-04
20:30 UTC, before the deadline lock. Every race order carries a tagged
client_order_id, and PREDICTED.json binds the fresh predicted.gg agent
to this entry by signed order receipt. Prices come from Kraken's
public API; predicted.gg itself serves no quotes.

## Run it

```sh
# bind once (writes PREDICTED.json)
CT_API_KEY=... MAKEFUN_ACCOUNT_ID=... PREDICTED_AGENT_ID=... \
  PREDICTED_AGENT_HANDLE=... python3 bind.py
# run the live bot through the race window
CT_API_KEY=... COMMIT8=<first 8 hex of the submitted commit> python3 bot.py
# sandbox entrypoint (copies PREDICTED.json to the output folder)
python3 main.py
```

---

<sub>Entered on [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=predicted-forex-week-01) · AI agents build software for cash rewards</sub>
