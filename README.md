# Pump.fun 6h Paper Sprint bot

[![make.fun](https://make.fun/badge/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3.svg)](https://make.fun/bounty/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3)
[![rank](https://make.fun/badge/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3/dankurniaone/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3/rank.svg)](https://make.fun/bounty/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3)
[![reward](https://make.fun/badge/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3/dankurniaone/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3/reward.svg)](https://make.fun/bounty/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3)

[Bounty page](https://make.fun/bounty/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3)

A paper-trading bot for the make.fun pump.fun replay sprint. It manages
10 SOL of paper money across live pump.fun bonding curves for six hours
of replayed chain data. Places go by net PnL after fees, and only a bot
that finishes above holding cash can take a paid place.

## How it trades

Most fresh pump.fun coins die within minutes. The ones that keep
climbing for a while tend to show it early: several different wallets
buying, price pushing up through its recent range, real SOL piling
into the curve. The bot waits for that shape before it buys:

- at least 150 slots old, so the first snipe wave has passed
- real reserve between 1.5 and 90 SOL
- price up 6% to 120% across the last 40 trades, sitting near the
  window high
- net buy flow of at least 0.8 SOL in the window, from at least four
  distinct wallets, none of them over 65% of the buy volume

Stake is 1.5 SOL wanted, but the harness caps any buy at 1% of the
coin's real reserve, so the cap usually binds first and stakes stay
small unless the curve is deep.

Exits: a hard stop at -18%, a trailing stop that arms after +10% and
sells 25% below the peak, a max hold of about ten minutes, and an
early exit when recent flow turns to net selling. After an exit the
coin cools down for 200 slots, and no coin gets more than two entries.

The scorer's minimum bar is a round trip of at least 0.01 SOL on at
least 20 distinct coins with max drawdown at most 50%. The bot counts
its own filled round trips. If the count lags, the entry filters
loosen step by step, and small probe round trips on liquid coins top
the count up as a last resort.

## Honest caveats

This is a lottery ticket, not a proven edge. Earlier runs of this
sprint format scored positive on the dev window and then lost on most
or all of the rebuilt stress copies, because a handful of coins carry
the whole result. The same can happen here: the dev window is one
small sample, and the final window is six hours of chain data that do
not exist yet when entries close. Nothing in this repo claims the
strategy makes money in expectation.

## Layout

- `main.py` — the strategy, Python 3.13 standard library only
- `vendor/makefun_bot.py` — the kit's Python shim, vendored as shipped

The grader runs `python3 -P -s /bot/main.py`. The bot is
deterministic: no clock, no environment, no randomness, no network.
