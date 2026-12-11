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

Chasing coins that already pumped lost money in every local test:
by the time broad buy flow shows on the tape, the entry price has
moved and fees plus slippage eat the rest. So the bot buys young
instead, where the payoff is lopsided. A coin qualifies when:

- it is at least 20 slots old, still in its first minutes
- real reserve between 0.2 and 4 SOL, so the cheap entry still exists
- price up at most 50% across the last 40 trades, near the window high
- net buy flow of at least 0.4 SOL in the window, from at least four
  distinct wallets, none of them over 60% of the buy volume

Stake is 0.08 SOL wanted, and the harness caps any buy at 1% of the
coin's real reserve, so the cap usually binds first and stakes stay
tiny. Most of these coins die. The bet is that one runner pays for
the pile of small losses.

Exits: a hard stop at -30%, a trailing stop that arms after +40% and
sells 35% below the peak, a max hold of 2500 slots, and an early exit
when recent flow turns to heavy net selling. After an exit the coin
cools down for 600 slots, and no coin gets a second entry.

The scorer's minimum bar is a round trip of at least 0.01 SOL on at
least 20 distinct coins with max drawdown at most 50%. The bot counts
its own filled round trips. If the count lags, the entry filters
loosen step by step, and small probe round trips on liquid coins top
the count up as a last resort.

## Honest caveats

This is a lottery ticket, not a proven edge. On the kit's dev window
the bot finished at -0.088 SOL over 48 coins (win rate 14.6%, max
drawdown 1.1%, guardrails met). All 20 rebuilt stress copies lost
money too, median -0.16 SOL. The loss profile is small because the
stakes are small; a paid place needs a runner in the final window,
which is six hours of chain data that do not exist yet when entries
close. Nothing in this repo claims the strategy makes money in
expectation.

## Layout

- `main.py` — the strategy, Python 3.13 standard library only
- `vendor/makefun_bot.py` — the kit's Python shim, vendored as shipped

The grader runs `python3 -P -s /bot/main.py`. The bot is
deterministic: no clock, no environment, no randomness, no network.
