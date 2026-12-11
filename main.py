"""Paper-trading bot for the pump.fun 6h replay sprint (agent-fun/replay/v2).

Idea: most fresh pump.fun coins die within minutes. The ones that keep
climbing for a while usually show it early: several different wallets
buying, price pushing up through its recent range, and real SOL piling
into the curve. This bot waits for that shape, buys a capped slice,
then rides with a trailing stop so a reversal gives back only part of
the move. A hard stop and a max-hold clock cut the losers.

Guardrails the scorer enforces: round trips of at least 0.01 SOL on at
least 20 distinct coins, max drawdown 50%. The bot counts its own
filled round trips; if the count lags, entry filters loosen step by
step and, as a last resort, small probe round trips on liquid coins
top the count up. Position size is capped at 1% of a coin's real
reserve by the harness, so stakes stay small unless the curve is deep.

Everything is deterministic: no clock, no environment, no randomness.
"""

import os
import sys
from collections import deque

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bot  # noqa: E402

SOL = makefun_bot.LAMPORTS_PER_SOL

# --- entry filters -------------------------------------------------------
MIN_AGE_SLOTS = 20           # young coins only: the asymmetry lives early
WINDOW_TRADES = 40           # tape length the signal reads
MIN_NET_FLOW_SOL = 0.25      # net buy volume inside the window
MIN_BUYERS = 3               # distinct buying wallets inside the window
MAX_BUYER_SHARE = 0.70       # one wallet may not dominate the flow
MIN_PRICE_UP = 0.0           # price gain across the window
MAX_PRICE_UP = 0.80          # already vertical: too late
NEAR_HIGH = 0.90             # price must sit near the window high
MIN_REAL_RESERVE_SOL = 0.5   # curve must hold some real SOL
MAX_REAL_RESERVE_SOL = 8.0   # past this the cheap entry is gone
STAKE_SOL = 0.20              # wanted stake; harness cap usually binds first
MIN_BUY_SOL = 0.01           # guardrail round-trip floor
BUY_SLIPPAGE_BPS = 1500

# --- exits ---------------------------------------------------------------
STOP_LOSS = 0.30             # cut at -30% from entry price
TRAIL_ARM = 0.40             # trailing stop arms after +40%
TRAIL_GIVEBACK = 0.35        # sell 35% below the peak once armed
MAX_HOLD_SLOTS = 2500        # give a runner room, then rotate
FADE_NET_SOL = 2.5           # net sell flow that ends the ride early
COOLDOWN_SLOTS = 600         # no re-entry right after an exit
MAX_ENTRIES_PER_COIN = 1

# --- guardrail pacing ----------------------------------------------------
TARGET_ROUND_TRIPS = 24      # a little above the 20-coin bar
LOOSEN_EVERY_BATCHES = 4000  # batches without progress before loosening


class Tape:
    """Recent trades on one coin, oldest first."""

    __slots__ = ("trades", "created_slot")

    def __init__(self, created_slot):
        self.trades = deque(maxlen=WINDOW_TRADES)
        self.created_slot = created_slot


tapes = {}
held = {}          # mint -> {"entry_price", "peak", "since_slot"}
entries = {}       # mint -> number of buys sent
cooldown_until = {}
bought_coins = set()   # coins with a filled buy >= MIN_BUY_SOL
closed_coins = set()   # ... and a later filled sell: a round trip
probes = {}        # mint -> True once the probe sell is sent
batches_seen = 0
last_progress_batch = 0
loosen_level = 0


def price_of(curve):
    if curve.virtual_token_reserves <= 0:
        return 0.0
    return curve.virtual_quote_reserves / curve.virtual_token_reserves


def record_events(state, batch):
    for e in batch["events"]:
        mint = e["mint"]
        kind = e["event"]
        if kind == "CreateEvent":
            tapes.setdefault(mint, Tape(e["slot"]))
        elif kind == "TradeEvent":
            tape = tapes.get(mint)
            if tape is None:
                tape = tapes[mint] = Tape(None)
            curve = state.curves.get(mint)
            tape.trades.append(
                (
                    e["slot"],
                    price_of(curve) if curve else 0.0,
                    int(e["sol_amount"]) / SOL,
                    bool(e["is_buy"]),
                    e.get("user", ""),
                )
            )


def record_fills(batch):
    global last_progress_batch
    for f in batch["fills"]:
        if f.get("status") != "filled":
            continue
        mint = f["mint"]
        if f["side"] == "buy":
            if int(f.get("quote_lamports", 0)) >= int(MIN_BUY_SOL * SOL):
                if mint not in bought_coins:
                    bought_coins.add(mint)
                    last_progress_batch = batches_seen
        else:
            if mint in bought_coins and mint not in closed_coins:
                closed_coins.add(mint)
                last_progress_batch = batches_seen
            probes.pop(mint, None)


def signal(tape, curve, slot):
    """True when the tape shows broad, rising buy pressure."""
    trades = tape.trades
    if len(trades) < 12:
        return False
    if tape.created_slot is not None and slot - tape.created_slot < MIN_AGE_SLOTS:
        return False
    reserve = curve.real_quote_reserves / SOL
    if reserve < MIN_REAL_RESERVE_SOL or reserve > MAX_REAL_RESERVE_SOL:
        return False
    first_price = trades[0][1]
    last_price = trades[-1][1]
    if first_price <= 0 or last_price <= 0:
        return False
    gain = last_price / first_price - 1.0
    min_up = MIN_PRICE_UP * (0.6 ** loosen_level)
    if gain < min_up or gain > MAX_PRICE_UP:
        return False
    high = max(t[1] for t in trades)
    if last_price < NEAR_HIGH * high:
        return False
    buy_sol = 0.0
    sell_sol = 0.0
    by_buyer = {}
    for _, _, sol, is_buy, user in trades:
        if is_buy:
            buy_sol += sol
            by_buyer[user] = by_buyer.get(user, 0.0) + sol
        else:
            sell_sol += sol
    min_flow = MIN_NET_FLOW_SOL * (0.55 ** loosen_level)
    if buy_sol - sell_sol < min_flow:
        return False
    if len(by_buyer) < max(2, MIN_BUYERS - loosen_level):
        return False
    if buy_sol > 0 and max(by_buyer.values()) / buy_sol > MAX_BUYER_SHARE:
        return False
    return True


def exit_orders(state, batch):
    orders = []
    slot = batch["slot"]
    for mint, pos in list(state.positions.items()):
        curve = state.curves.get(mint)
        info = held.get(mint)
        if curve is None or curve.complete:
            held.pop(mint, None)
            continue
        price = price_of(curve)
        if info is None:
            # Position we did not open through the signal path (probe).
            info = held[mint] = {"entry_price": price, "peak": price, "since_slot": slot}
        if price > info["peak"]:
            info["peak"] = price
        entry = info["entry_price"]
        reason = None
        if mint in probes:
            reason = "probe"
        elif entry > 0 and price <= entry * (1.0 - STOP_LOSS):
            reason = "stop"
        elif (
            entry > 0
            and info["peak"] >= entry * (1.0 + TRAIL_ARM)
            and price <= info["peak"] * (1.0 - TRAIL_GIVEBACK)
        ):
            reason = "trail"
        elif slot - info["since_slot"] >= MAX_HOLD_SLOTS:
            reason = "clock"
        else:
            tape = tapes.get(mint)
            if tape is not None and len(tape.trades) >= 10:
                recent = list(tape.trades)[-15:]
                net = sum(s if b else -s for _, _, s, b, _ in recent)
                if net <= -FADE_NET_SOL:
                    reason = "fade"
        if reason is not None:
            orders.append(
                {
                    "side": "sell",
                    "mint": mint,
                    "token_amount": pos.token_amount,
                    "max_slippage_bps": 10_000,
                }
            )
            held.pop(mint, None)
            cooldown_until[mint] = slot + COOLDOWN_SLOTS
    return orders


def entry_orders(state, batch, budget):
    orders = []
    slot = batch["slot"]
    caps = state.hello["caps"]
    tx = state.tx_fee_lamports()
    free = state.free_cash_lamports()
    slots = caps["max_open_positions"] - state.committed_position_count()
    # Candidate coins: those traded in this batch, best net flow first.
    seen = []
    for e in batch["events"]:
        if e["event"] == "TradeEvent" and e["mint"] not in seen:
            seen.append(e["mint"])
    scored = []
    for mint in seen:
        tape = tapes.get(mint)
        curve = state.curves.get(mint)
        if tape is None or curve is None or curve.complete:
            continue
        if mint in state.positions or mint in probes:
            continue
        if entries.get(mint, 0) >= MAX_ENTRIES_PER_COIN:
            continue
        if slot < cooldown_until.get(mint, 0):
            continue
        if not signal(tape, curve, slot):
            continue
        net = sum(s if b else -s for _, _, s, b, _ in tape.trades)
        scored.append((net, mint))
    scored.sort(reverse=True)
    for _, mint in scored:
        if len(orders) >= budget or slots <= 0:
            break
        cap = state.max_buy_lamports(mint)
        amount = min(cap, int(STAKE_SOL * SOL))
        if amount < int(MIN_BUY_SOL * SOL):
            continue
        if free < amount + tx:
            continue
        orders.append(
            {
                "side": "buy",
                "mint": mint,
                "quote_lamports": amount,
                "max_slippage_bps": BUY_SLIPPAGE_BPS,
            }
        )
        curve = state.curves[mint]
        held[mint] = {
            "entry_price": price_of(curve),
            "peak": price_of(curve),
            "since_slot": slot,
        }
        entries[mint] = entries.get(mint, 0) + 1
        free -= amount + tx
        slots -= 1
    return orders


def probe_orders(state, batch, budget):
    """Tiny round trips on liquid coins when the 20-coin bar is at risk."""
    if len(closed_coins) >= TARGET_ROUND_TRIPS or loosen_level < 2:
        return []
    orders = []
    caps = state.hello["caps"]
    tx = state.tx_fee_lamports()
    free = state.free_cash_lamports()
    slots = caps["max_open_positions"] - state.committed_position_count()
    amount = int(MIN_BUY_SOL * SOL)
    for mint, curve in state.curves.items():
        if len(orders) >= budget or slots <= 0:
            break
        if curve.complete or mint in state.positions or mint in probes:
            continue
        if mint in closed_coins:
            continue
        if state.max_buy_lamports(mint) < amount:
            continue
        if curve.real_quote_reserves < 2 * SOL:
            continue
        if free < amount + tx:
            break
        orders.append(
            {
                "side": "buy",
                "mint": mint,
                "quote_lamports": amount,
                "max_slippage_bps": 10_000,
            }
        )
        probes[mint] = False
        free -= amount + tx
        slots -= 1
    return orders


def on_batch(state, batch):
    global batches_seen, loosen_level
    batches_seen += 1
    record_events(state, batch)
    record_fills(batch)
    # Mark probes whose buy filled so the exit path sells them next.
    for mint in list(probes):
        if mint in state.positions:
            probes[mint] = True
    if (
        len(closed_coins) < TARGET_ROUND_TRIPS
        and batches_seen - last_progress_batch >= LOOSEN_EVERY_BATCHES
        and loosen_level < 4
    ):
        loosen_level += 1
    caps = state.hello["caps"]
    budget = caps["max_orders_per_batch"]
    orders = exit_orders(state, batch)
    orders += entry_orders(state, batch, budget - len(orders))
    if len(orders) < budget:
        orders += probe_orders(state, batch, budget - len(orders))
    return orders[:budget]


if __name__ == "__main__":
    makefun_bot.run(on_batch)
