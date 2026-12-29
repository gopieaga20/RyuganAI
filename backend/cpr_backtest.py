"""Backtest and chart history for the CPR sweep strategy (cpr_sweep.py). The rules are NOT changed here: every signal comes from
cpr_sweep.evaluate() and every stop from cpr_sweep.plan(), so this simulates exactly what the live paper test does:

  each day, the first signal whose stop is not too wide (plan() is None for those, and the next signal is tried);
  entry at the open of the candle after the signal candle (the live test buys right after the candle closes);
  exit when the underlying trades at / beyond the stop (at the stop, or at the open if it gaps through), else at the first candle from 15:15;
  one trade a day per symbol.

The stop and target can be changed for the backtest only (Settings; the defaults are the live rules, so a default run IS the paper test):
  stop "sweep" (the strategy: the sweep's extreme + a buffer, at least min_risk, skip the signal when wider than max_risk) or "points" (fixed
  points from the entry); target "none" (the strategy: hold to the stop or 15:15), "points", "rr" (a multiple of the risk) or "level" (the next
  resistance for a CE / support for a PE: CPR, pivot, R1/R2 or S1/S2, previous high/low) or "sr" (target_pts, but out earlier at the nearest
  support / resistance between target_min and target_pts from the entry; swing highs / lows of the previous session and today included); room_min > 0 skips a trade whose next level is closer.
  unit "pts": Nifty points, other symbols scale them by price / 25,000, as the live rules do. unit "pct": every distance (buffer, least / widest
  stop, fixed stop, fixed target, room) is a percentage of the symbol's own price, Nifty included.
  trail "breakeven": once the trade is trail_trigger in profit, the stop moves to the entry; "trail": from then on the stop follows the best
  price at trail_gap behind it (never loosened). The stop moves only after a candle CLOSES (it uses that candle's high / low), so a candle never
  both sets and hits its own new stop; an exit there is "Trail stop".
  entry "rejection": after the sweep signal, wait (up to rej_wait candles) for a candle that comes back to the CPR (low within 0.05% of the
  top for a CE, or below it), closes back above the top AND the VWAP, with a lower wick at least rej_wick x its body and 40% of its range
  (mirror for a PE at the CPR bottom). A close back inside the CPR first cancels it. The trade is then planned from that candle's close
  (the stop still beyond the sweep's extreme) and entered at the next open; no rejection = no trade from that signal.
  entry "structure": after the sweep, wait (up to rej_wait candles) for a higher low (CE) / lower high (PE): price makes a high, pulls back
  (a lower low), then a candle CLOSES above that swing high. The pullback's low is the HL; it must be above the sweep's low and not below the
  CPR bottom (it may sit in the CPR). A close below the CPR bottom cancels; an HL that fails the checks restarts the count. The trade is
  planned from the breaking candle with the HL as the stop's extreme (stop beyond the HL + buffer). PE: the mirror (LH under the CPR top).
  max_trades > 1 (backtest only; the strategy takes one): after a trade closes, the next signal from the exit candle on may give another trade,
  up to max_trades a day; a signal skipped by the room check then skips only itself. Lots / lot size are request options (qty = lots x lot).
  Timeframe (request option tf, backtest only): 1 or 3 (Angel's own 1 / 3-minute candles, a limited number of recent days: FINE_DAYS), 5 (the strategy), 10, 15, 30 or 60-minute candles, built from the 5-minute candles from 09:15
  (resample()); the same rules then run on those candles (signal candles starting 09:30-14:30, out from the candle starting 15:15).

Strategy (backtest only): "cpr" = the CPR sweep above. "vwap" = VWAP cross (vwap_signals()): after a close across the VWAP, a higher low and a
green candle closing above the previous high (CE), or a rejection candle then the next green candle (vwap_entry hl / rejection / either; wait
and wick from rej_wait / rej_wick). Stop "vwap": vwap_stop beyond the VWAP at the signal candle (no least / widest limit); the other stop modes
use the signal candle's low / high as the extreme. Sectors (any strategy): "all" / "two" keeps a signal only when all / all but one of the chosen sectors (sector_list from SECTORS, default the
top 3: Financials, IT, Energy; each the weighted move of its heavyweights since today's open, from 5-minute candles completed by the signal candle's close) are with the trade.
Entry rules (any strategy, off by default): r2_on / r2_pts (rule A): no entry when R2 (CE) / S2 (PE) is that far or less ahead of the entry. flat_on / flat_near / flat_move (rule B,
flat_vwap_stall()): for an entry before 12:00, no entry when the day's high (CE) / low (PE) up to the signal candle is flat_near or more beyond the entry and the VWAP moved less than
flat_move the trade's way over the 30 minutes to the signal candle.
near_on / near_pts (the three CPR + VWAP strategies, off by default): no entry when an earlier swing high (CE) / low (PE) of today or the previous session is
that close ahead of the entry (swing_near()).
"vwap_simple" = VWAP breakout (simple_signals()): the breakout candle closes across the VWAP (above = CE, below = PE). If the next candle is green (CE) / red (PE) and closes
beyond the breakout candle's high / low, enter at the candle after; else enter when a later candle trades beyond that high / low (break_entry(), within rej_wait candles; a close back
across the VWAP cancels it). simple_gap (0 = off): the day's first candle closing more than this above the CPR top allows only CE, more than this below it only PE, nearer both. No CPR-side check.
"cpr_vwap_ab" = "cpr_vwap_rules" with entry rules A and B (r2_on, flat_on) always on.
"vwap_trendline" = VWAP + trendline breakout (trendline_signals()): today's falling line through two swing highs (trend_swing candles each side) is broken by a close above it and
above the VWAP (CE); the rising line through two swing lows by a close below it and below the VWAP (PE). In at the next open. The Option chain tab offers it.
"cpr_vwap_rules" = CPR + VWAP with four rules (each has its own switch, rules_*_on, and 0 = off too): 1 rules_move: the day's first candle moved that many points (high to low), green and above the VWAP (CE) / red and below it (PE), and the next candle closes on the same side of the VWAP and is green (CE) / red (PE): enter at the candle after (opening_signal()); 2 rules_early: a cross candle
whose high-to-low move is that many points is entered at the next candle (no retest; rules_signals()); 3 rules_break: the entry waits for price to trade beyond the signal candle's high (CE) / low (PE) within that many
candles (break_entry(): in at that level, or the open on a gap; a close back across the VWAP first cancels it); 4 rules_hammer: when the signal candle is a strong hammer (CE) / inverted hammer (PE)
(strong_hammer(): tail >= that x body and 60% of the range) the stop is its low / high instead of the VWAP stop. "cpr_vwap_late" = CPR + VWAP with a late-entry skip: the CPR + VWAP signals, dropped when the signal candle has already closed late_move or more beyond the
close of the VWAP cross (breakout) candle in the trade's direction (price has run, the entry would chase it). "cpr_vwap" = CPR + VWAP: the same VWAP cross signals, but a CE only when the signal candle closes above the CPR top, a PE only below the
bottom (cpr_side "vwap": the VWAP must be beyond the CPR as well). "vwap_early" = VWAP early cross (early_signals()): the cross candle itself
is the signal (closes early_cross beyond the VWAP, body >= half its range, at most early_chop VWAP crosses in the last 12 candles, from 10:00
the VWAP moved at least early_flat over the last 12 candles); early_reverse "on": a valid opposite cross closes the open trade at that
candle's close ("VWAP flip") and that cross may open the other side. The entry modes and the candle colour option are CPR-only. Levels for the room check and the
"next level" target are still the day's CPR levels.

Results are in underlying points, plus a MODELLED option P&L per lot (no historical option prices exist): an ATM option, delta 0.5, premium a share
of the price (0.55% for indices, 2% for stocks), time decay, Rs 40 brokerage a round trip and a bid-ask spread on the premium.
"""
from __future__ import annotations

import asyncio
import json
import bisect
import datetime as dt
import math
import time
from dataclasses import dataclass, replace
from typing import Callable, Literal, Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, model_validator

import auth
import autotrader
import chandelier
import cpr_sweep as cs
import ema_cross
import ema_vwma
import doc_strategies
import own_strategies
import fib_ext
import liquidity
import smc

router = APIRouter(prefix="/api/cpr")
hooks: dict = {"history": None, "lot": None, "active": None, "contracts": None, "future": None, "allowed": None}        # set by main.py: async (price_symbol, days, interval "5m" | "1m" | "3m") -> candles {t (s), o, h, l, c, v}; und -> lot size
INDEX_PREM, STOCK_PREM, INDEX_THETA, STOCK_THETA, DELTA = 0.0055, 0.02, 0.07, 0.03, 0.5
ANGEL = {"NIFTY 50": "^NSEI", "BANK NIFTY": "^NSEBANK", "SENSEX": "^BSESN"}


def price_symbol(sym: str) -> str:
    s = sym.strip().upper()
    if s in ANGEL:
        return ANGEL[s]
    return s if s.startswith("^") or s.endswith(".NS") else s + ".NS"


def _minute(c: dict) -> int:
    t = cs._ist(c)
    return t.hour * 60 + t.minute


TIMEFRAMES = (1, 3, 5, 10, 15, 30, 60)
FINE_DAYS = {1: 210, 3: 540}          # tf 1 / 3 minutes: Angel serves only about this many calendar days of those candles (probed 6 Dec 2026: 1-minute from 27 Apr 2026; 3-minute checked back to Jun 2025, may go further)


def resample(candles: list, minutes: int, base: int = 5) -> list:
    """`base`-minute candles (5, or 1 / 3 for the finest timeframes) -> `minutes`-minute candles, each session counted from 09:15 IST (t = the first candle's start)."""
    if minutes == base:
        return candles
    out, key = [], None
    for c in candles:
        t = cs._ist(c)
        k = (t.date(), (t.hour * 60 + t.minute - 555) // minutes)
        if k == key:
            b = out[-1]
            b["h"], b["l"], b["c"], b["v"] = max(b["h"], c["h"]), min(b["l"], c["l"]), c["c"], (b.get("v") or 0) + (c.get("v") or 0)
            if "fv" in c:
                b["fv"] = b.get("fv", 0) + c["fv"]
        else:
            key = k
            out.append({"t": c["t"] - ((t.hour * 60 + t.minute - 555) % minutes) * 60, "o": c["o"], "h": c["h"], "l": c["l"], "c": c["c"], "v": c.get("v") or 0,
                        **({"fv": c["fv"]} if "fv" in c else {})})
    return out


def option_pnl(points: float, entry: float, held_days: float, is_index: bool, lot: int, spread_pct: float) -> float:
    """Modelled P&L of 1 lot of the ATM option for a move of `points` in the trade's direction."""
    p0 = entry * (INDEX_PREM if is_index else STOCK_PREM)
    theta = INDEX_THETA if is_index else STOCK_THETA
    exit_p = max(0.0, p0 + DELTA * points - theta * held_days * p0)
    return lot * (exit_p - p0) - 40.0 - lot * p0 * spread_pct / 100


@dataclass
class Settings:
    unit: str = "pts"                 # pts (Nifty points) | pct (% of the symbol's price) | own (the symbol's own points)
    stop_mode: str = "sweep"          # sweep | points | vwap (VWAP strategy: beyond the VWAP by vwap_stop) | rule (vwap_sr: the rule's own)
    buffer: float = cs.BUFFER
    min_risk: float = cs.MIN_RISK
    max_risk: float = cs.MAX_RISK
    stop_pts: float = 30.0
    target_mode: str = "points" if cs.TARGET_PTS else "none"     # none | points | rr | level | sr (default: the live rule)
    target_min: float = 30.0          # target "sr": a support / resistance at least this far (and before target_pts) ends the trade there
    target_pts: float = cs.TARGET_PTS or 40.0
    target_rr: float = 2.0
    room_min: float = cs.ROOM_MIN
    trail_mode: str = "none"          # none | breakeven | trail
    trail_trigger: float = 40.0
    trail_gap: float = 30.0
    reject_on: bool = False           # leave at a candle's close when price is rejected at a resistance (CE) / support (PE) ahead of the entry (rejected())
    reject_near: float = 10.0         # ... the candle has to come this close to the level
    entry: str = "signal"             # signal (the strategy: next candle) | rejection (wait for a rejection of the CPR) | structure (HL / LH)
    rej_wait: int = 12
    rej_wick: float = 1.0
    max_trades: int = 1               # trades a day (the strategy: 1)
    candle: str = "any"               # any (the strategy) | match: the signal candle must be red for a PE, green for a CE
    strategy: str = "cpr"             # cpr (the CPR sweep) | vwap (VWAP cross) | cpr_vwap (VWAP cross on the CPR's side only) | vwap_early (enter on the cross candle) | cpr_vwap_late (CPR + VWAP, no entry after a late_move run from the cross) | cpr_vwap_rules (CPR + VWAP + entry and hammer-stop rules) | vwap_simple (VWAP breakout + follow-through) | cpr_vwap_ab (cpr_vwap_rules with entry rules A and B always on) | vwap_trendline (trendline breakout on the VWAP's side)
    sr_rules: str = "both"            # vwap_sr (VWAP + support / resistance, vwap_sr.py): both | 1 | 2; one CE and one PE a day; stop and target "rule"
    sr_skip: float = 0.0              # vwap_sr: no entry when price turned back before 20 to this many points ahead (0 = off)
    sr_floor: float = 0.3             # vwap_sr_stock: the least stop, in percent of the price
    sr_target_r: float = 2.0          # vwap_sr_stock: the target is a 15-minute level between 1x and this many times the stop, else this many times the stop
    sr_room: float = 20.0             # vwap_sr target "rule": a 15-minute level at least this far ahead is the target ...
    sr_fixed: float = 100.0           # ... else this many points ahead
    smc_entry: str = "choch"          # smc (Smart Money Concepts + VWAP, smc.py): choch | all (CHoCH and BOS) | ob (order block retest); stop "rule" = the order block
    smc_buffer: float = 5.0           # smc: the stop this far beyond the order block / pivot
    liq_entry: str = "either"         # liq (order block + FVG + liquidity, liquidity.py): enter on the return to the fvg | ob | either; stop and target "rule"
    liq_gap: float = 3.0              # liq: the least fair value gap
    liq_buffer: float = 5.0           # liq: the stop this far beyond the sweep
    liq_wait: int = 12                # liq: candles from the sweep to the gap, and from the gap to the entry
    liq_mss: bool = True              # liq: the gap must also break the last swing against the trade
    liq_vwap: bool = False            # liq: only on the VWAP's side
    liq_gap_open: bool = False        # liq: a gap open beyond yesterday's low / high that closes back counts as the sweep
    ema_buffer: float = 1.0           # ema (EMA 9/21, ema_cross.py): the stop this far beyond the retest candle; target: cross | points | reject
    vwma_buffer: float = 10.0         # vwma (EMA 9 + VWMA 20, ema_vwma.py): the stop this far beyond the crossover candle; out at a close past the VWMA
    fib_leg: float = 80.0             # fib (Fibonacci extension, fib_ext.py): the least swing it is drawn on
    fib_buffer: float = 10.0          # fib: the stop this far beyond 0.5; half booked at 1.0 (stop to the entry), the rest at 2.0
    fib_near_on: bool = False         # fib: an entry with yesterday's high / R1 / the first 15 minutes' high (CE) or low / S1 / low (PE) within fib_near points ahead waits for a close beyond it
    fib_near: float = 10.0
    fib_one_side: bool = True          # fib: only the side of the day's bigger swing so far (no PE on the pullback of a larger rise)
    doc_sd: float = 2.0               # doc_* (the strategy sheet, doc_strategies.py): VWAP band width in standard deviations (9-12)
    doc_swing: float = 3.0            # doc_* 3-6: the least swing the Fib is drawn on, in average candles (no points: it fits any price)
    doc_trail: bool = False           # doc_*: move the stop to each new higher low (lower high)
    doc_half: bool = True             # doc_* 11 / 12: book half at VWAP on the way to the other band
    doc_flip: str = ""                # doc_*: condition ids changed from their default (doc_strategies.CONDITIONS), comma separated
    doc_near: float = 10.0            # doc_e9v_*: resistance (CE) / support (PE) this close ahead: wait
    own_max_away: float = 50.0        # r_cpr: skip a signal candle that closes farther than this from the CPR or VWAP (0 = off)
    own_retest: bool = True           # r_cpr: after the breakout, wait for price to come back to the line
    own_skip_shapes: bool = True      # r_cpr: no entry off a doji, hammer or inverted hammer
    own_vol: float = 1.5              # r_orb: the breakout candle's volume against the 20 before it (0: not checked)
    own_inside: bool = True           # r_orbx: also enter when price comes back inside the first candle, across VWAP
    own_buffer: float = 0.2           # r_orbx: how far beyond the range a close must be, % of price
    own_reverse: bool = True          # r_cprorb: also enter on a turn from S1 / S2 (CE) or R1 / R2 (PE)
    own_body: bool = True             # r_pivot: the signal candle is green with open and close above VWAP (CE), red and below (PE)
    own_colour: bool = True           # r_orb: no CE off a red signal candle, no PE off a green one
    own_sr_near: float = 30.0         # r_orb: no CE with an earlier swing high this close above the entry, no PE with a swing low below (0: off)
    own_break: bool = True            # r_cpr: in only once the signal candle's high (PE: low) is crossed
    own_pa_entry: bool = True         # r_* (own_strategies.py): the entry candle must be a price-action candle
    own_pa_exit: bool = True          # r_*: an engulfing candle the other way closes the trade
    own_trail: bool = False           # r_*: move the stop to each new higher low (lower high)
    own_half: bool = True             # r_*: book half at Target 1 and run the rest to Target 2 (off: all out at Target 1)
    ce_atr: int = 22                  # r_ce (chandelier.py): candles of the ATR and of the highest / lowest close
    ce_mult: float = 3.0              # how many ATR the bands stand away
    ce_close: bool = True             # highest / lowest close (off: high / low)
    ce_htf: bool = False              # only with the trend of a higher timeframe's EMA
    ce_htf_tf: int = 240
    ce_htf_len: int = 63
    ce_adx: bool = False              # only with ADX at least ce_adx_min
    ce_adx_min: float = 20.0
    ce_adx_len: int = 14
    ce_filter: str = "none"           # smooth the close first: none | kalman | llama
    ce_filter_len: int = 20
    ce_stop: str = "atr"              # atr | line (trails the band) | both
    ce_sl: float = 1.0                # the stop, in ATR
    ce_tp1: float = 1.0               # targets, in multiples of the risk
    ce_tp2: float = 2.0
    ce_tp3: float = 3.0
    ce_book: str = "half"             # half (1, 2) | thirds (1, 2, 3) | tp1 | tp2 | tp3 (all there) | none
    ce_be: bool = True                # after the first part, the stop moves to the entry
    ce_flip: bool = True              # out when the trend turns the other way
    ce_wm: bool = False               # after the turn, wait for a W (CE) / M (PE) to break its middle peak / dip
    ce_wm_tol: float = 0.75           # the two lows / highs at most this many ATR apart
    ce_wm_height: float = 1.0         # the middle at least this many ATR away from them
    ce_wm_wait: int = 15              # the break must come within this many candles of the second low / high
    ce_wm_recent: int = 10            # a W / M that broke up to this many candles before the turn counts
    ce_conf: bool = False             # the entry candle must close beyond the entry point with ce_conf_pct % of its body
    ce_conf_pct: float = 50.0
    ce_conf_at: str = "line"          # the entry point: line (the band / W-M middle the signal broke) | close (the signal candle's close)
    ce_conf_wait: int = 5             # candles after the signal in which that candle must come
    ce_near: bool = False             # a signal that closes too near the band waits for a candle that closes clear of it
    ce_near_atr: float = 0.25         # near = less than this many ATR beyond the band
    ce_near_by: str = "clear"         # the waited-for candle closes beyond the band by that distance (clear) | by anything (close)
    ce_near_wait: int = 10            # candles after the signal in which it must come
    ce_wide: float = 0.0              # no entry when the last ce_atr closes span more ATR than this (0 = off)
    doc_max_stop: float = 0.0         # doc_*: skip a trade whose stop is farther than this from the entry (0 = off)
    trend_swing: int = 2              # vwap_trendline: a swing high / low is not exceeded by this many candles each side
    sectors: str = "off"              # off | all (every sector in sector_list with the trade since today's open) | two (all but one)
    last_signal: str = "14:30"        # no signal candle starting after this IST time (the strategy: 14:30)
    cpr_side: str = "close"           # cpr_vwap: close (the signal candle closes beyond the CPR) | vwap (the VWAP is beyond it too)
    vwap_entry: str = "either"        # VWAP strategy: hl (higher low + breakout) | rejection (rejection candle, then a green one) | either
    vwap_stop: float = 25.0           # stop_mode "vwap": the stop this far beyond the VWAP at the signal candle
    vwap_pullback: str = "beyond"     # VWAP higher low: beyond (the pullback must not trade through the VWAP) | any
    early_cross: float = 15.0         # vwap_early: the cross candle closes at least this far beyond the VWAP
    early_chop: int = 2               # vwap_early: at most this many VWAP crosses in the last 12 candles (this one included)
    early_flat: float = 8.0           # vwap_early: from 10:00, skip when the VWAP moved less than this over the last 12 candles (0 = off)
    late_move: float = 40.0           # cpr_vwap_late: skip the signal when its candle closed this far or more beyond the cross candle's close
    first_entry: str = "09:30"        # any strategy: no entry candle starting before this (IST). The signal candles already start at 09:30; only rule 1 can enter earlier
    near_on: bool = False             # CPR + VWAP strategies: no entry when an earlier swing high (CE) / low (PE) is near_pts or less ahead of the entry
    near_pts: float = 20.0
    swing_on: bool = False            # any strategy: a CE only after a higher swing low, a PE only after a lower swing high (structure_ok)
    r2_on: bool = False               # rule A: no entry when R2 (CE) / S2 (PE) is r2_pts or less ahead
    r2_pts: float = 25.0
    flat_on: bool = False             # rule B: before 12:00, no entry under the day's high (CE) / over its low (PE) with a flat VWAP
    flat_near: float = 15.0           # the day's high / low is at least this far beyond the entry
    flat_move: float = 5.0            # and the VWAP moved less than this the trade's way in 30 minutes
    simple_gap: float = 50.0          # vwap_simple: first candle's close this far above / below the CPR top = CE only / PE only (0 = off)
    rules_move: float = 50.0          # cpr_vwap_rules, rule 1: the first candle of the day moved this far (high to low), green above the VWAP / red below it, and the next candle closes on the same side and is green (CE) / red (PE): enter at the one after (0 = off). Was: skip the signal when its candle closed this far or more beyond the cross candle's close (0 = off)
    rules_early: float = 30.0         # cpr_vwap_rules, rule 2: a cross candle (the signal candle) whose high-to-low move is at least this is entered at the next candle, no retest (0 = off)
    rules_break: int = 3              # cpr_vwap_rules, rule 3: enter when price trades beyond the signal candle's high (CE) / low (PE) within this many candles (0 = off: next open)
    rules_move_on: bool = True        # cpr_vwap_rules: one switch for each rule (off keeps the number but ignores the rule)
    rules_early_on: bool = True
    rules_break_on: bool = True
    rules_hammer_on: bool = True
    rules_hammer: float = 2.0         # cpr_vwap_rules, rule 4: a signal candle that is a strong hammer (CE) / inverted hammer (PE), tail >= this x body and 60% of its range, puts the stop at its low / high (0 = off)
    early_reverse: str = "on"         # vwap_early: on = a valid opposite cross closes the trade (at that candle's close) and may open the other side


def trailed(stop: float, entry: float, d: int, best: float, k: float, cfg: Settings) -> float:
    """The stop after a candle whose most favourable price was `best` (the stop never moves back)."""
    if cfg.trail_mode == "none" or d * (best - entry) < cfg.trail_trigger * k:
        return stop
    new = entry if cfg.trail_mode == "breakeven" else best - d * cfg.trail_gap * k
    return new if d * (new - stop) > 0 else stop


def scale(und: str, price: float, cfg: Settings) -> float:
    """Price units per settings unit: % of the price, or a Nifty point (other symbols: price / 25,000, as the live rules). An option's own chart: a premium point."""
    if cfg.unit == "pct":
        return price / 100
    if cfg.unit == "own":                                      # points of whichever symbol it is, as typed
        return 1.0
    return 1.0 if und in (cs.UNDERLYING, "OPTION") else price / 25000


def plan(sig: dict, und: str, cfg: Settings) -> Optional[dict]:
    """The stop for a signal (from its close, as the live test does), or None when the sweep stop is wider than max_risk."""
    price, d = sig["close"], sig["dir"]
    k = scale(und, price, cfg)
    if cfg.stop_mode == "day":                                            # an option's own chart: the stop is set from the day's low at the fill
        return {"stop": price, "risk": 0.0}
    if "rule_stop" in sig and cfg.stop_mode in ("rule", "sweep"):         # vwap_sr: the stop its rule gives
        stop = sig["rule_stop"]
        return {"stop": stop, "risk": d * (price - stop)} if d * (price - stop) > 0 else None
    if cfg.stop_mode == "vwap":
        stop = sig["vwap"] - d * cfg.vwap_stop * k
        return {"stop": stop, "risk": d * (price - stop)} if d * (price - stop) > 0 else None
    if cfg.stop_mode == "points":
        risk = cfg.stop_pts * k
    else:
        risk = max(cfg.min_risk * k, d * (price - sig["extreme"]) + cfg.buffer * k)
        if risk > cfg.max_risk * k:
            return None
    return {"stop": price - d * risk, "risk": risk}


def sr_levels(levels: Optional[dict], recent: list) -> list:
    """Support / resistance prices: the CPR top / bottom, pivot, R1 / S1, R2 / S2, previous day's high / low, and the swing highs / lows
    (a high / low not exceeded by the 2 candles each side) in `recent` (the previous session and today's candles before the entry)."""
    out = []
    if levels:
        rng = levels["pdh"] - levels["pdl"]
        out += [levels[k] for k in ("top", "bottom", "pivot", "r1", "s1", "pdh", "pdl")] + [levels["pivot"] + rng, levels["pivot"] - rng]
    for j in range(2, len(recent) - 2):
        near = [recent[j + q] for q in (-2, -1, 1, 2)]
        if recent[j]["h"] >= max(x["h"] for x in near):
            out.append(recent[j]["h"])
        if recent[j]["l"] <= min(x["l"] for x in near):
            out.append(recent[j]["l"])
    return out


def turn_target(entry: float, d: int, k: float, entry_t: int, sessions: list, prev_day: list, cfg: Settings) -> float:
    """Target "turn" (any strategy): the first 15-minute turning level (previous high / low, swings of the 15-minute candles over by the entry) that is
    at least target_min ahead and before target_pts, else target_pts ahead. `sessions`: the last sessions' candles up to and including the entry's day."""
    import vwap_sr                                                           # it imports this module
    series = [c for c in sessions if c["t"] < entry_t]
    bar = min((b["t"] - a["t"] for a, b in zip(series, series[1:]) if b["t"] > a["t"]), default=60)
    return vwap_sr.target_for(entry, d, vwap_sr.turning(series, prev_day, bar)(entry_t), k, cfg.target_min, cfg.target_pts)[0]


def sr_target(entry: float, d: int, prices: list, least: float, most: float) -> float:
    """The fixed target (`most` price units from the entry), or the nearest support / resistance before it that is at least `least` away."""
    ahead = [x for x in prices if least <= d * (x - entry) < most]
    return (min(ahead) if d > 0 else max(ahead)) if ahead else entry + d * most


def rejection_levels(sessions: list, prev_day: list, levels: Optional[dict]):
    """levels_at(t): the resistances / supports known at time t: the previous day's high / low, the swings of the 15-minute candles over by then, and R1 / S1 / R2 / S2."""
    import vwap_sr                                                           # it imports this module
    bar = min((b["t"] - a["t"] for a, b in zip(sessions, sessions[1:]) if b["t"] > a["t"]), default=60)
    turned = vwap_sr.turning(sessions, prev_day, bar)
    pivots = []
    if levels:
        rng = levels["pdh"] - levels["pdl"]
        pivots = [levels["r1"], levels["s1"], levels["pivot"] + rng, levels["pivot"] - rng]
    return lambda t: turned(t) + pivots


def rejected(c: dict, d: int, level: float, near: float) -> bool:
    """Was price turned back at `level` by this candle (d +1: a resistance above a CE, -1: a support below a PE)? It came within `near` of the level (or went
    through it), closed back on the entry's side, and either left a wick at least as long as its body there or closed against the trade."""
    far = c["h"] if d > 0 else c["l"]
    if d * (far - level) < -near or d * (c["c"] - level) >= 0:
        return False
    wick = far - max(c["o"], c["c"]) if d > 0 else min(c["o"], c["c"]) - far
    return d * (c["c"] - c["o"]) < 0 or wick >= abs(c["c"] - c["o"])


def target(entry: float, d: int, stop: float, und: str, levels: Optional[dict], cfg: Settings, recent: Optional[list] = None) -> Optional[float]:
    k = scale(und, entry, cfg)
    if cfg.target_mode == "sr":
        return sr_target(entry, d, sr_levels(levels, recent or []), cfg.target_min * k, cfg.target_pts * k)
    if cfg.target_mode == "points":
        return entry + d * cfg.target_pts * k
    if cfg.target_mode == "rr":
        return entry + d * cfg.target_rr * abs(entry - stop)
    if cfg.target_mode == "level" and levels:
        room = cs.room(entry, d, levels)
        return entry + d * room if room else None
    return None


REJ_TOL = 0.0005


def rejection(today: list, sig: dict, levels: dict, weighted: bool, cfg: Settings) -> Optional[dict]:
    """The first candle after the signal that rejects the CPR in the signal's direction (see the module notes), or None."""
    d = sig["dir"]
    lvl = levels["top"] if d > 0 else levels["bottom"]
    total = weight = 0.0
    waited = 0
    for c in today:
        w = (c.get("v") or 1) if weighted else 1
        total += (c["h"] + c["l"] + c["c"]) / 3 * w
        weight += w
        if c["t"] <= sig["t"]:
            continue
        waited += 1
        if waited > cfg.rej_wait or _minute(c) > cs.LAST_MIN:
            return None
        vwap = total / weight
        if d * (c["c"] - lvl) <= 0:                                           # back inside the CPR: the breakout failed
            return None
        rng, body = c["h"] - c["l"], abs(c["c"] - c["o"])
        wick = (min(c["o"], c["c"]) - c["l"]) if d > 0 else (c["h"] - max(c["o"], c["c"]))
        touched = (c["l"] <= lvl * (1 + REJ_TOL)) if d > 0 else (c["h"] >= lvl * (1 - REJ_TOL))
        if touched and d * (c["c"] - vwap) > 0 and rng > 0 and wick >= cfg.rej_wick * body and wick >= 0.4 * rng:
            return c
    return None


def structure(today: list, sig: dict, levels: dict, cfg: Settings) -> Optional[tuple]:
    """(breaking candle, HL / LH price) for a higher low (CE) / lower high (PE) after the signal, or None. Prices are mirrored for a PE so one
    piece of logic serves both: for a PE 'high' means the low, 'above' means below."""
    d = sig["dir"]
    hi_of = (lambda c: c["h"]) if d > 0 else (lambda c: -c["l"])
    lo_of = (lambda c: c["l"]) if d > 0 else (lambda c: -c["h"])
    hold = d * (levels["bottom"] if d > 0 else levels["top"])                # the HL may not go through the far side of the CPR
    sweep = d * sig["extreme"]
    after = [c for c in today if c["t"] > sig["t"]]
    sc = next(c for c in today if c["t"] == sig["t"])
    swing, pull, prev = hi_of(sc), None, sc
    for n, c in enumerate(after, 1):
        if n > cfg.rej_wait or _minute(c) > cs.LAST_MIN:
            return None
        cl = d * c["c"]
        if cl < hold:                                                         # closed through the CPR: the move failed
            return None
        if pull is None:
            if lo_of(c) < lo_of(prev):
                pull = lo_of(c)                                               # the pullback starts
            else:
                swing = max(swing, hi_of(c))
        else:
            pull = min(pull, lo_of(c))
            if cl > swing:                                                    # broke the swing high: the pullback low is a higher low
                if pull > sweep and pull >= hold:
                    return c, d * pull
                swing, pull = max(swing, hi_of(c)), None                     # not a valid HL: start again from here
        prev = c
    return None


def vwap_signals(today: list, weighted: bool, mode: str = "either", wick: float = 1.0, wait: int = 12, hl_beyond: bool = True) -> list:
    """VWAP cross signals for one session: [{t, dir, extreme, close, vwap, breakout_t}] in time order (signal candles starting 09:30-14:30).
    CE: a candle closes above the VWAP after the previous one closed below it (the cross). Within `wait` candles, while no candle closes back
    below the VWAP, either
      "hl": a pullback (a candle with a lower low than the one before) whose low stays above the cross candle's low AND above the VWAP
            (hl_beyond; a pullback that trades through the VWAP ends the HL path until the next cross), then a green candle that closes
            above the previous candle's high, or
      "rejection": a candle above the VWAP whose lower wick is at least `wick` x its body and 40% of its range, then the next green candle.
    The signal is that last candle (entry at the next open); one signal per cross. PE: the mirror. "either": whichever comes first."""
    out, vw, total, weight = [], [], 0.0, 0.0
    for c in today:
        w = (c.get("v") or 1) if weighted else 1
        total += (c["h"] + c["l"] + c["c"]) / 3 * w
        weight += w
        vw.append(total / weight)
    setup = None
    for i in range(1, len(today)):
        c, p, v = today[i], today[i - 1], vw[i]
        if setup and (setup["d"] * (c["c"] - v) <= 0 or i - setup["i"] > wait):
            setup = None
        if setup:
            d, got = setup["d"], None
            lo, hi = (c["l"], p["h"]) if d > 0 else (c["h"], p["l"])            # this candle's pullback side, the previous candle's breakout side
            green = d * (c["c"] - c["o"]) > 0
            if mode in ("hl", "either") and setup["hl"] is not None and setup["hl_ok"] and green and d * (c["c"] - hi) > 0:
                got = "hl"
            if not got and mode in ("rejection", "either") and setup["rej"] and green:
                got = "rejection"
            if got:
                if cs.FIRST_MIN <= _minute(c) <= cs.LAST_MIN:
                    out.append({"t": c["t"], "dir": d, "extreme": c["l"] if d > 0 else c["h"], "close": c["c"], "vwap": round(v, 2),
                                "breakout_t": setup["t"], "how": got})
                setup = None
                continue
            if d * (lo - (p["l"] if d > 0 else p["h"])) < 0:                   # a lower low (CE) / higher high (PE): the pullback
                setup["hl"] = lo if setup["hl"] is None else (min if d > 0 else max)(setup["hl"], lo)
                if hl_beyond and d * (lo - v) <= 0:                             # the pullback came back through the VWAP
                    setup["hl_ok"] = False
                if d * (setup["hl"] - setup["x"]) <= 0:                         # not a higher low (lower high): the setup fails
                    setup = None
                    continue
            if _rejection(c, d, v, wick):
                setup["rej"] = True
        if not setup:
            d = 1 if p["c"] < vw[i - 1] and c["c"] > v else -1 if p["c"] > vw[i - 1] and c["c"] < v else 0
            if d:
                setup = {"d": d, "i": i, "t": c["t"], "x": c["l"] if d > 0 else c["h"], "hl": None, "hl_ok": True, "rej": _rejection(c, d, v, wick)}
    return out


def _vwap_line(today: list, weighted: bool) -> list:
    """The session's running VWAP at each candle (typical price; volume-weighted when the symbol has volume)."""
    vw, total, weight = [], 0.0, 0.0
    for c in today:
        w = (c.get("v") or 1) if weighted else 1
        total += (c["h"] + c["l"] + c["c"]) / 3 * w
        weight += w
        vw.append(total / weight)
    return vw


def opening_signal(today: list, weighted: bool, min_move: float) -> list:
    """Rule 1: the day's first candle moved at least `min_move` points (high to low) and is green and closed above the VWAP (CE) / red and closed below it (PE);
    if the next candle then also closes on the same side of the VWAP and is green (CE) / red (PE), that second candle is the signal (how "open", entered at the next candle's open)."""
    if min_move <= 0 or len(today) < 3:
        return []
    c0, c1 = today[0], today[1]
    vw = _vwap_line(today[:2], weighted)
    d = 1 if c0["c"] > c0["o"] and c0["c"] > vw[0] else -1 if c0["c"] < c0["o"] and c0["c"] < vw[0] else 0
    if not d or c0["h"] - c0["l"] < min_move or d * (c1["c"] - vw[1]) <= 0 or d * (c1["c"] - c1["o"]) <= 0:
        return []
    return [{"t": c1["t"], "dir": d, "extreme": c1["l"] if d > 0 else c1["h"], "close": c1["c"], "vwap": round(vw[1], 2), "breakout_t": c0["t"], "how": "open"}]


def rules_signals(today: list, weighted: bool, mode: str, wick: float, wait: int, hl_beyond: bool, big_body: float, open_move: float = 0.0) -> list:
    """CPR + VWAP rules, rule 2: the VWAP cross signals (vwap_signals) plus, for every cross candle (a close across the VWAP) whose high-to-low move in the
    cross direction is at least `big_body` (0 = off), an early signal on that candle itself (how "early"; entered at the next open, no retest). A cross that gave
    an early signal gives no later one. Signal candles start 09:30-14:30."""
    base = vwap_signals(today, weighted, mode, wick, wait, hl_beyond)
    opening = opening_signal(today, weighted, open_move)
    if opening:                                                                   # rule 1 signal; another signal on the same candle is dropped
        base = [s for s in base if s["t"] != opening[0]["t"]] + opening
    if big_body <= 0:
        return sorted(base, key=lambda s: s["t"])
    vw = _vwap_line(today, weighted)
    early = {}
    for i in range(1, len(today)):
        c, p, v = today[i], today[i - 1], vw[i]
        d = 1 if p["c"] < vw[i - 1] and c["c"] > v else -1 if p["c"] > vw[i - 1] and c["c"] < v else 0
        if d and c["h"] - c["l"] >= big_body and cs.FIRST_MIN <= _minute(c) <= cs.LAST_MIN:
            early[c["t"]] = {"t": c["t"], "dir": d, "extreme": c["l"] if d > 0 else c["h"], "close": c["c"], "vwap": round(v, 2), "breakout_t": c["t"], "how": "early"}
    return sorted([s for s in base if s["breakout_t"] not in early or s.get("how") == "open"] + [e for e in early.values() if not opening or e["t"] != opening[0]["t"]], key=lambda s: s["t"])


def simple_signals(today: list, weighted: bool) -> list:
    """VWAP breakout: candle B closes across the VWAP; the signal is the next candle N (not one that closed back across). N green (CE) / red (PE) and closed beyond B's
    high / low: how "close" (in at the next open). Otherwise how "break": in when a later candle trades beyond B's high / low ("level"). B starts 09:30 or later, N by 14:30."""
    vw = _vwap_line(today, weighted)
    out = []
    for i in range(1, len(today) - 1):
        p, b, n = today[i - 1], today[i], today[i + 1]
        d = 1 if p["c"] <= vw[i - 1] and b["c"] > vw[i] else -1 if p["c"] >= vw[i - 1] and b["c"] < vw[i] else 0
        if not d or _minute(b) < cs.FIRST_MIN or _minute(n) > cs.LAST_MIN or d * (n["c"] - vw[i + 1]) <= 0:
            continue
        level = b["h"] if d > 0 else b["l"]
        confirmed = d * (n["c"] - n["o"]) > 0 and d * (n["c"] - level) > 0
        out.append({"t": n["t"], "dir": d, "extreme": b["l"] if d > 0 else b["h"], "close": n["c"], "vwap": round(vw[i + 1], 2),
                    "breakout_t": b["t"], "how": "close" if confirmed else "break", "level": level})
    return out


def trendline_signals(today: list, weighted: bool, swing: int = 2) -> list:
    """VWAP + trendline breakout for one session. CE: the line runs from a swing high through the last swing high, which is lower (a swing: a high not exceeded by `swing`
    candles each side, known only once those after it have closed), and no close has been above it since the first; the signal candle closes above the line and above the
    VWAP. PE: the mirror with rising swing lows. A line broken on the wrong side of the VWAP is spent. "line" = [t1, price1, t2, price2] for the chart. 09:30-14:30."""
    vw, out = _vwap_line(today, weighted), []
    for i, c in enumerate(today):
        if not cs.FIRST_MIN <= _minute(c) <= cs.LAST_MIN:
            continue
        for d, key in ((1, "h"), (-1, "l")):
            swings = [j for j in range(swing, i - swing) if all(d * (today[j][key] - today[q][key]) >= 0 for q in range(j - swing, j + swing + 1))]
            if not swings:
                continue
            b = swings[-1]
            a = next((j for j in reversed(swings[:-1]) if d * (today[j][key] - today[b][key]) > 0), None)
            if a is None:
                continue
            pa, pb = today[a][key], today[b][key]
            line = lambda x: pa + (pb - pa) * (x - a) / (b - a)
            if any(d * (today[x]["c"] - line(x)) > 0 for x in range(a + 1, i)):
                continue
            if d * (c["c"] - line(i)) > 0 and d * (c["c"] - vw[i]) > 0:
                since = today[b:i + 1]
                out.append({"t": c["t"], "dir": d, "extreme": min(x["l"] for x in since) if d > 0 else max(x["h"] for x in since), "close": c["c"], "vwap": round(vw[i], 2),
                            "breakout_t": c["t"], "how": "trendline", "line": [today[a]["t"], pa, today[b]["t"], pb]})
    return out


def break_entry(today: list, vw: list, sig: dict, wait: int) -> Optional[tuple]:
    """Rule 3: (entry candle, entry price) for the first of the `wait` candles after the signal candle that trades beyond its high (CE) / low (PE): in at that
    level (at the open when it gaps through). A candle that has not broken it and closes back across the VWAP cancels it, as does the 15:15 square-off."""
    d = sig["dir"]
    i0 = next(i for i, c in enumerate(today) if c["t"] == sig["t"])
    sc = today[i0]
    level = sig.get("level", sc["h"] if d > 0 else sc["l"])                  # vwap_simple waits for the breakout candle's level
    for i in range(i0 + 1, min(len(today), i0 + 1 + wait)):
        c = today[i]
        if _minute(c) >= cs.EXIT_MIN:
            return None
        if d * ((c["h"] if d > 0 else c["l"]) - level) > 0:
            return c, (c["o"] if d * (c["o"] - level) > 0 else level)
        if d * (c["c"] - vw[i]) <= 0:
            return None
    return None


def swing_near(recent: list, entry: float, d: int, dist: float) -> Optional[float]:
    """The nearest earlier swing high ahead of a CE (swing low ahead of a PE) that is `dist` or less from the entry, or None. A swing is a high / low not
    exceeded by the 2 candles each side, from `recent` (the previous session and today's candles before the entry)."""
    key, near = "h" if d > 0 else "l", None
    for j in range(2, len(recent) - 2):
        level = recent[j][key]
        if all(d * (level - recent[j + q][key]) >= 0 for q in (-2, -1, 1, 2)) and 0 <= d * (level - entry) <= dist:
            near = level if near is None or d * (near - level) > 0 else near
    return near


def flat_vwap_stall(today: list, vw: list, sig_t: int, entry: float, d: int, near: float, move: float) -> bool:
    """Rule B: the day's high (CE) / low (PE) up to the signal candle is `near` or more beyond the entry, and the VWAP moved less than `move` the trade's way over
    the 30 minutes ending with the signal candle (from the day's first candle when the day is younger than that)."""
    i = next(i for i, c in enumerate(today) if c["t"] == sig_t)
    back = max((j for j in range(i + 1) if today[j]["t"] <= sig_t - 1800), default=0)
    extreme = max(c["h"] for c in today[:i + 1]) if d > 0 else min(c["l"] for c in today[:i + 1])
    return d * (extreme - entry) >= near and d * (vw[i] - vw[back]) < move


def strong_hammer(c: dict, d: int, wick: float) -> bool:
    """Rule 4: a hammer (CE: a long lower tail) / inverted hammer (PE: a long upper tail): the tail is at least `wick` x the body and 60% of the range."""
    rng, body = c["h"] - c["l"], abs(c["c"] - c["o"])
    tail = min(c["o"], c["c"]) - c["l"] if d > 0 else c["h"] - max(c["o"], c["c"])
    return rng > 0 and tail >= wick * body and tail >= 0.6 * rng


def early_signals(today: list, weighted: bool, cross: float, chop: int, flat: float) -> list:
    """VWAP early cross signals for one session (prices already in the symbol's units): the signal is the cross candle itself (entry at the
    next open). CE: the previous candle closed below the VWAP, this one closes at least `cross` above it, green, body >= half its range;
    at most `chop` VWAP crosses in the last 12 candles (this one included); from 10:00 the VWAP must have moved at least `flat` over the
    last 12 candles (flat 0 = off). PE: the mirror. Signal candles start 09:30-14:30 (cs.FIRST_MIN / LAST_MIN)."""
    vw, total, weight = [], 0.0, 0.0
    for c in today:
        w = (c.get("v") or 1) if weighted else 1
        total += (c["h"] + c["l"] + c["c"]) / 3 * w
        weight += w
        vw.append(total / weight)
    side = [1 if c["c"] > v else -1 if c["c"] < v else 0 for c, v in zip(today, vw)]
    out = []
    for i in range(1, len(today)):
        c, v = today[i], vw[i]
        d = 1 if side[i - 1] < 0 and side[i] > 0 else -1 if side[i - 1] > 0 and side[i] < 0 else 0
        if not d or not cs.FIRST_MIN <= _minute(c) <= cs.LAST_MIN:
            continue
        rng, body = c["h"] - c["l"], d * (c["c"] - c["o"])
        if d * (c["c"] - v) < cross or rng <= 0 or body < 0.5 * rng:
            continue
        flips = sum(1 for j in range(max(1, i - 11), i + 1) if side[j] and side[j - 1] and side[j] != side[j - 1])
        if flips > chop:
            continue
        if flat > 0 and _minute(c) >= 600 and abs(v - vw[max(0, i - 12)]) < flat:
            continue
        out.append({"t": c["t"], "dir": d, "extreme": c["l"] if d > 0 else c["h"], "close": c["c"], "vwap": round(v, 2), "breakout_t": c["t"], "how": "early"})
    return out


SECTORS = {"Financials": {"HDFCBANK": 13, "ICICIBANK": 9, "KOTAKBANK": 2.7, "AXISBANK": 3, "SBIN": 3},   # Nifty sectors from their heavyweights
           "IT": {"INFY": 5, "TCS": 3}, "Energy": {"RELIANCE": 8.5},                                # (approximate index weights); the first three
           "Telecom": {"BHARTIARTL": 4.5}, "Infra": {"LT": 4}, "FMCG": {"ITC": 3.5, "HINDUNILVR": 2},  # are the biggest and the default
           "Auto": {"MARUTI": 1.8, "M&M": 2.6}, "Pharma": {"SUNPHARMA": 1.6}}
TOP3 = ["Financials", "IT", "Energy"]


def sector_gate(stocks: dict, need: int, bar_secs: int, names: Optional[list] = None) -> Callable[[dict], bool]:
    """stocks: {symbol: 5-minute candles}; names: the sectors to check (default TOP3). Returns ok(sig): at the signal candle's close (sig t + bar_secs), at least `need` of them are
    with the trade since today's open (weighted % change of the sector's stocks from their first candle of the day, completed candles only)."""
    prep = {}
    for sym, cands in stocks.items():
        ends, rows, day, op = [], [], None, None
        for c in cands:
            d = cs._ist(c).date()
            if d != day:
                day, op = d, c["o"]
            ends.append(c["t"] + 300)
            rows.append((d, (c["c"] - op) / op if op else 0.0))
        prep[sym] = (ends, rows)

    def ok(sig: dict) -> bool:
        t_close, day, agree = sig["t"] + bar_secs, cs._ist(sig).date(), 0
        for name in names or TOP3:
            weights, m, n = SECTORS[name], 0.0, 0.0
            for sym, w in weights.items():
                if sym not in prep:
                    continue
                ends, rows = prep[sym]
                i = bisect.bisect_right(ends, t_close) - 1
                if i >= 0 and rows[i][0] == day:
                    m, n = m + w * rows[i][1], n + w
            if n and sig["dir"] * m > 0:
                agree += 1
        return agree >= need
    return ok


def cpr_side_ok(sig: dict, levels: Optional[dict], side: str) -> bool:
    """CPR + VWAP: a CE only above the CPR top, a PE only below the bottom (the signal's close; with side "vwap" the VWAP as well)."""
    if not levels:
        return False
    edge = levels["top"] if sig["dir"] > 0 else levels["bottom"]
    return sig["dir"] * (sig["close"] - edge) > 0 and (side != "vwap" or sig["dir"] * (sig["vwap"] - edge) > 0)


def _rejection(c: dict, d: int, vwap: float, wick: float) -> bool:
    """A rejection candle on the trade's side of the VWAP: lower wick (CE) / upper wick (PE) >= wick x body and >= 40% of the range."""
    rng, body = c["h"] - c["l"], abs(c["c"] - c["o"])
    tail = min(c["o"], c["c"]) - c["l"] if d > 0 else c["h"] - max(c["o"], c["c"])
    return rng > 0 and d * (c["c"] - vwap) > 0 and tail >= wick * body and tail >= 0.4 * rng


def simulate(candles: list, und: str, lot: int = 1, spread_pct: float = 0.5, start: Optional[dt.date] = None, end: Optional[dt.date] = None,
             cfg: Optional[Settings] = None, gate: Optional[Callable[[dict], bool]] = None) -> dict:
    """candles: 5-minute candles {t (s), o, h, l, c, v}, oldest first, covering the period plus a few sessions before it.
    Returns {days: [{day, levels, vwap_close, trade | None, skipped}], trades: [...]}."""
    by = cs.sessions(candles)
    days = sorted(by)
    is_index = und in ("NIFTY", "BANKNIFTY", "SENSEX")
    cfg = cfg or Settings()
    if cfg.strategy == "cpr_vwap_ab":                                           # the entry & hammer rules with A and B always on
        cfg = replace(cfg, strategy="cpr_vwap_rules", r2_on=True, flat_on=True)
    ema = cfg.strategy == "ema"
    if ema:                                                                     # its own five rules only: none of the other filters or exits
        cfg = replace(cfg, stop_mode=cfg.stop_mode if cfg.stop_mode in ("day", "points") else "rule", entry="signal", candle="any", room_min=0, trail_mode="none",
                      reject_on=False, near_on=False, r2_on=False, flat_on=False)
        gate = None
    vwma = cfg.strategy == "vwma"
    if vwma:                                                                    # its own rules only; the exit is a close past the VWMA
        cfg = replace(cfg, stop_mode=cfg.stop_mode if cfg.stop_mode in ("day", "points") else "rule", target_mode="none", entry="signal", candle="any", room_min=0,
                      trail_mode="none", reject_on=False, near_on=False, r2_on=False, flat_on=False)
        gate = None
    fib = cfg.strategy == "fib"
    if fib:                                                                     # its own stop and two targets
        cfg = replace(cfg, stop_mode=cfg.stop_mode if cfg.stop_mode in ("day", "points") else "rule", target_mode="rule", entry="signal", candle="any", room_min=0,
                      trail_mode="none", reject_on=False, near_on=False, r2_on=False, flat_on=False)
        gate = None
    out_days, trades = [], []
    zones = []                                                                  # liq: what the charts draw (liquidity.signals)
    flips = {c["t"]: s for c, s in zip(candles, chandelier.states(candles, cfg))} if cfg.strategy == chandelier.KEY else {}      # its bands run on across days
    for k, day in enumerate(days):
        k_day = k                                                             # (k is reused below for the unit scale)
        if k < 2 or (start and day < start) or (end and day > end):
            continue
        window = [c for d in days[max(0, k - 3): k + 1] for c in by[d]]       # three earlier sessions: the previous day's levels and recent swings
        r = cs.evaluate(window, day, weighted=und != cs.UNDERLYING)
        today = by[day]
        row = {"day": day.isoformat(), "levels": r["levels"], "trade": None, "trades": [], "skipped": 0}
        free_from = 0                                                         # no new trade before the last one has closed
        if cfg.strategy in doc_strategies.NAMES:                              # the strategy sheet: its own entries, stops and exits
            before = [c for d in days[max(0, k - 3): k] for c in by[d]]
            row["trades"] = doc_day(cfg, und, day, today, before, lot, spread_pct, is_index, zones)
            row["trade"] = row["trades"][0] if row["trades"] else None
            trades += row["trades"]
            out_days.append(row)
            continue
        if cfg.strategy in own_strategies.NAMES:                             # the owner's four: their own entries, stops and targets
            before = [c for d in days[max(0, k - 3): k] for c in by[d]]
            row["trades"] = ce_day(cfg, und, day, today, flips, lot, spread_pct, is_index) if flips else own_day(cfg, und, day, today, before, lot, spread_pct, is_index, zones)
            row["trade"] = row["trades"][0] if row["trades"] else None
            trades += row["trades"]
            out_days.append(row)
            continue
        vw = cfg.strategy in ("vwap", "cpr_vwap", "cpr_vwap_late", "cpr_vwap_rules", "vwap_early", "vwap_simple", "vwap_trendline", "vwap_sr", "vwap_sr_cpr", "vwap_sr_stock", "smc", "liq", "ema", "vwma", "fib")
        sr = cfg.strategy in ("vwap_sr", "vwap_sr_cpr", "vwap_sr_stock")
        stock = cfg.strategy == "vwap_sr_stock"
        simple = cfg.strategy == "vwap_simple"
        rules = cfg.strategy == "cpr_vwap_rules"
        vwl = _vwap_line(today, und != cs.UNDERLYING) if rules or simple or cfg.flat_on else None
        last_min = int(cfg.last_signal[:2]) * 60 + int(cfg.last_signal[3:])
        first_min = int(cfg.first_entry[:2]) * 60 + int(cfg.first_entry[3:])
        if cfg.strategy == "vwap_early":
            ke = scale(und, today[0]["o"], cfg) if today else 1.0
            sigs = early_signals(today, und != cs.UNDERLYING, cfg.early_cross * ke, cfg.early_chop, cfg.early_flat * ke)
        elif simple:
            sigs = simple_signals(today, und != cs.UNDERLYING)
            if cfg.simple_gap > 0 and r["levels"] and today:                      # the first candle closed well above / below the CPR top: that side only
                gap, least = today[0]["c"] - r["levels"]["top"], cfg.simple_gap * scale(und, today[0]["c"], cfg)
                if abs(gap) > least:
                    sigs = [s for s in sigs if s["dir"] * gap > 0]
        elif sr:
            import vwap_sr                                                        # it imports this module
            recent5 = [c for d in days[max(0, k - vwap_sr.DAYS + 1): k + 1] for c in by[d]]
            sigs = [{"t": s["t"], "dir": s["dir"], "close": s["entry"], "vwap": s["vwap"], "rule_stop": s["stop"], "rule_target": s["target"], "sr_rule": s["rule"]}
                    for s in vwap_sr.signals(recent5, und, "1" if stock else cfg.sr_rules, vwap_sr.CPR_NEAR if cfg.strategy == "vwap_sr_cpr" else None, cfg.sr_skip, cfg.sr_room, cfg.sr_fixed,
                                              cfg.sr_floor if stock else 0, cfg.sr_target_r if stock else 0)]
        elif cfg.strategy == "smc":
            bars = [c for d in days[max(0, k - smc.DAYS + 1): k + 1] for c in by[d]]
            ks = scale(und, today[0]["o"], cfg) if today else 1.0
            sigs = smc.signals(bars, _vwap_line(today, und != cs.UNDERLYING), cfg.smc_entry, cfg.smc_buffer * ks)
        elif cfg.strategy == "liq":
            bars = [c for d in days[max(0, k - liquidity.DAYS + 1): k + 1] for c in by[d]]
            ks = scale(und, today[0]["o"], cfg) if today else 1.0
            sigs = liquidity.signals(bars, _vwap_line(today, und != cs.UNDERLYING), cfg.liq_entry, cfg.liq_gap * ks, cfg.liq_buffer * ks, cfg.liq_wait, cfg.liq_mss, cfg.liq_vwap, cfg.target_rr, cfg.liq_gap_open, zones)
        elif ema:
            bars = [c for d in days[max(0, k - ema_cross.DAYS + 1): k + 1] for c in by[d]]
            ks = scale(und, today[0]["o"], cfg) if today else 1.0
            sigs = ema_cross.signals(bars, cfg.ema_buffer * ks)
        elif vwma:
            bars = [c for d in days[max(0, k - ema_vwma.DAYS + 1): k + 1] for c in by[d]]
            ks = scale(und, today[0]["o"], cfg) if today else 1.0
            sigs = ema_vwma.signals(bars, cfg.vwma_buffer * ks)
        elif fib:
            ks = scale(und, today[0]["o"], cfg) if today else 1.0
            sigs = fib_ext.signals(today, cfg.fib_leg * ks, cfg.fib_buffer * ks, first_min, last_min, cfg.fib_one_side)
        elif cfg.strategy == "vwap_trendline":
            sigs = trendline_signals(today, und != cs.UNDERLYING, cfg.trend_swing)
        elif rules:
            kr = scale(und, today[0]["o"], cfg) if today else 1.0
            sigs = rules_signals(today, und != cs.UNDERLYING, cfg.vwap_entry, cfg.rej_wick, cfg.rej_wait, cfg.vwap_pullback == "beyond", (cfg.rules_early if cfg.rules_early_on else 0) * kr, (cfg.rules_move if cfg.rules_move_on else 0) * kr)
        else:
            sigs = vwap_signals(today, und != cs.UNDERLYING, cfg.vwap_entry, cfg.rej_wick, cfg.rej_wait, cfg.vwap_pullback == "beyond") if vw else r["signals"]
        flips = {s["t"]: s["dir"] for s in sigs} if cfg.strategy == "vwap_early" and cfg.early_reverse == "on" else {}
        if ema and cfg.target_mode == "cross":
            flips = ema_cross.crosses(bars)
        vwma_at = {}                                                          # vwma: the line a close past ends the trade
        if vwma:
            with_volume, _, line = ema_vwma.lines(bars)
            vwma_at = {c["t"]: v for c, v in zip(with_volume, line)}
        for sig in sigs:
            if sig["t"] < free_from and not sr:                                # vwap_sr: its one CE and one PE are each taken, as alerted
                continue
            if cfg.strategy in ("cpr_vwap", "cpr_vwap_late", "cpr_vwap_rules") and not cpr_side_ok(sig, r["levels"], cfg.cpr_side):
                row["skipped"] += 1
                continue
            if cfg.strategy == "cpr_vwap_late":                                  # price already ran from the cross candle's close: do not chase it
                cross = next((c for c in today if c["t"] == sig.get("breakout_t")), None)
                if cross is not None and sig["dir"] * (sig["close"] - cross["c"]) >= cfg.late_move * scale(und, sig["close"], cfg):
                    row["skipped"] += 1
                    continue
            if cfg.candle == "match" and not vw:
                sc = next((c for c in today if c["t"] == sig["t"]), None)
                if sc is None or sig["dir"] * (sc["c"] - sc["o"]) <= 0:              # a PE needs a red candle, a CE a green one
                    row["skipped"] += 1
                    continue
            if vw:
                pass
            elif cfg.entry == "rejection":
                rc = rejection(today, sig, r["levels"], und != cs.UNDERLYING, cfg) if r["levels"] else None
                if rc is None:
                    row["skipped"] += 1
                    continue
                sig = {**sig, "t": rc["t"], "close": rc["c"], "breakout_t": sig["t"]}
            elif cfg.entry == "structure":
                got = structure(today, sig, r["levels"], cfg) if r["levels"] else None
                if got is None:
                    row["skipped"] += 1
                    continue
                sig = {**sig, "t": got[0]["t"], "close": got[0]["c"], "extreme": got[1], "breakout_t": sig["t"]}
            if sig["t"] < free_from and not sr:
                continue
            if _minute(sig) > last_min:                                       # later than "no new trades after"
                break
            if cfg.swing_on and not structure_ok((by[days[k_day - 1]] if k_day else []) + [c for c in today if c["t"] <= sig["t"]], sig["dir"]):
                row["skipped"] += 1
                continue
            if gate and not gate(sig):                                        # the top 3 sectors do not agree
                row["skipped"] += 1
                continue
            p = plan(sig, und, cfg)
            if not p:
                row["skipped"] += 1
                continue
            nxt = [c for c in today if c["t"] > sig["t"]]
            entry = None
            wait_break = cfg.rules_break if rules and cfg.rules_break_on and sig.get("how") not in ("early", "open") else cfg.rej_wait if simple and sig.get("how") == "break" else 0
            if wait_break > 0 and nxt:                                            # rule 3 / vwap_simple: in when price breaks the level, not at the next open
                brk = break_entry(today, vwl, sig, wait_break)
                if brk is None:
                    row["skipped"] += 1
                    continue
                entry_c, entry = brk
                nxt = [c for c in today if c["t"] >= entry_c["t"]]
            if not nxt:
                break
            d = sig["dir"]
            if entry is None:
                entry_c = nxt[0]
                entry = sig.get("fill", entry_c["o"])                           # ema: bought at the retest candle's high / low
            if fib and cfg.fib_near_on and cfg.fib_near > 0:                          # a level just ahead: wait for a close beyond it, then in at the next open
                waited = fib_ext.wait_breakout(today, entry_c, entry, d, fib_ext.level_set(r["levels"], today, d), cfg.fib_near * scale(und, entry, cfg), last_min)
                if waited is None:
                    row["skipped"] += 1
                    continue
                entry_c, entry = waited
                nxt = [c for c in today if c["t"] >= entry_c["t"]]
            if _minute(entry_c) < first_min:                                       # earlier than the trade start time
                row["skipped"] += 1
                continue
            stop = p["stop"] if cfg.stop_mode in ("sweep", "vwap", "rule") else entry - d * p["risk"]       # a fixed-points stop is measured from the fill
            if rules and cfg.rules_hammer_on and cfg.rules_hammer > 0 and sig.get("how") not in ("early", "open"):                      # rule 4: a strong hammer / inverted hammer signal candle: the stop is its low / high
                sc = next((c for c in today if c["t"] == sig["t"]), None)
                if sc is not None and strong_hammer(sc, d, cfg.rules_hammer) and d * (entry - (sc["l"] if d > 0 else sc["h"])) > 0:
                    stop = sc["l"] if d > 0 else sc["h"]
            day_lv = None
            if cfg.stop_mode == "day":                                              # buy only: stop at the day's low, target at its high, before the entry
                day_lv = autotrader.option_exit_levels(today, entry_c["t"], entry)
                if day_lv is None:
                    row["skipped"] += 1
                    continue
                stop = day_lv["stop"]
            k = scale(und, entry, cfg)
            if cfg.near_on and cfg.near_pts > 0 and cfg.strategy in ("cpr_vwap", "cpr_vwap_late", "cpr_vwap_rules"):    # right under resistance / over support
                before = (by[days[k_day - 1]] if k_day else []) + [c for c in today if c["t"] < entry_c["t"]]
                if swing_near(before, entry, d, cfg.near_pts * k) is not None:
                    row["skipped"] += 1
                    continue
            if cfg.r2_on and r["levels"] and not sr:                                           # rule A: R2 / S2 just ahead
                lv = r["levels"]
                if 0 <= d * (lv["pivot"] + d * (lv["pdh"] - lv["pdl"]) - entry) <= cfg.r2_pts * k:
                    row["skipped"] += 1
                    continue
            if cfg.flat_on and not sr and _minute(entry_c) < 12 * 60 and flat_vwap_stall(today, vwl, sig["t"], entry, d, cfg.flat_near * k, cfg.flat_move * k):
                row["skipped"] += 1                                                 # rule B: stalled under the day's high / over its low
                continue
            if cfg.room_min > 0 and r["levels"] and not sr:
                room = cs.room(entry, d, r["levels"])
                if room is not None and room < cfg.room_min * k:                     # too close to the next level: no trade today
                    row["skipped"] += 1
                    if cfg.max_trades <= 1:
                        break
                    continue
            recent = (by[days[k_day - 1]] if k_day else []) + [c for c in today if c["t"] < entry_c["t"]] if cfg.target_mode == "sr" else None
            if day_lv:
                tgt = day_lv["target"]
            elif cfg.target_mode == "rule":
                tgt = sig.get("rule_target")
            elif cfg.target_mode == "turn":                                     # any strategy: a 15-minute turning level, else fixed points
                tgt = turn_target(entry, d, k, entry_c["t"], [c for x in days[max(0, k_day - 4): k_day + 1] for c in by[x]], by[days[k_day - 1]] if k_day else [], cfg)
            else:
                tgt = target(entry, d, stop, und, r["levels"], cfg, recent)
            if fib and tgt is not None and d * (tgt - entry) <= 0:                  # opened past the second target: nothing left to take
                row["skipped"] += 1
                continue
            half = sig["t1"] if fib and not day_lv and d * (sig["t1"] - entry) > 0 else None      # fib: book half here, stop to the entry
            banked, share, half_t = 0.0, 1.0, None
            if d * (entry - stop) <= 0:                                      # opened beyond the stop: out at once
                exit_px, exit_c, why = entry, entry_c, "SL (gap)"
            else:
                exit_px, exit_c, why = None, None, None
                cur = stop                                                        # the live stop, moved by the trailing rule
                near = cfg.reject_near * k
                levels_at = rejection_levels([c for x in days[max(0, k_day - 4): k_day + 1] for c in by[x]], by[days[k_day - 1]] if k_day else [], r["levels"]) if cfg.reject_on or cfg.target_mode == "reject" else None
                before = None                                                     # the candle walked just before this one
                for c in nxt:
                    if _minute(c) >= cs.EXIT_MIN:                                 # no 15:15 candle: the last price before it, not the 15:25 closing print
                        late = _minute(c) > cs.EXIT_MIN and before is not None
                        exit_px, exit_c, why = (before["c"], before, "15:15") if late else (c["o"], c, "15:15")
                        break
                    before = c
                    far = c["l"] if d > 0 else c["h"]
                    if d * (far - cur) <= 0:
                        gapped = d * (c["o"] - cur) <= 0
                        exit_px, exit_c, why = (c["o"] if gapped else cur), c, ("SL" if cur == stop else "Trail stop")
                        break
                    best = c["h"] if d > 0 else c["l"]
                    if half is not None and half_t is None and d * (best - half) >= 0:
                        banked, share, half_t, cur = 0.5 * d * (half - entry), 0.5, c["t"], entry
                    if tgt is not None and d * (best - tgt) >= 0:                   # the stop is checked first: a candle touching both counts as a loss
                        exit_px, exit_c, why = (c["o"] if d * (c["o"] - tgt) >= 0 else tgt), c, "Target"
                        break
                    if flips.get(c["t"]) == -d:                                         # a valid opposite VWAP / EMA cross: out at its close
                        exit_px, exit_c, why = c["c"], c, "EMA cross" if ema else "VWAP flip"
                        break
                    if c["t"] in vwma_at and d * (c["c"] - vwma_at[c["t"]]) < 0:
                        exit_px, exit_c, why = c["c"], c, "VWMA close"
                        break
                    if levels_at and any(d * (x - entry) > near and rejected(c, d, x, near) for x in levels_at(c["t"])):
                        exit_px, exit_c, why = c["c"], c, "Rejected"
                        break
                    cur = trailed(cur, entry, d, best, k, cfg)
                if exit_px is None:
                    exit_c = nxt[-1]
                    exit_px, why = exit_c["c"], "end of data"
            points = banked + share * d * (exit_px - entry)
            held = (exit_c["t"] - entry_c["t"]) / 86400
            trade = {"day": day.isoformat(), "dir": d, "signal_t": sig["t"], "breakout_t": sig.get("breakout_t"), "entry_t": entry_c["t"], "entry": round(entry, 2), "stop": round(stop, 2),
                     "target": round(tgt, 2) if tgt is not None else None, "risk": round(abs(entry - stop), 2), "exit_t": exit_c["t"], "exit": round(exit_px, 2), "why": why,
                     "exit_stop": round(cur, 2) if why != "SL (gap)" else round(stop, 2), "points": round(points, 2),
                     "pct": round(points / entry * 100, 3), "pnl": round(option_pnl(points, entry, held, is_index, lot, spread_pct), 2)}
            if "line" in sig:
                trade["line"] = sig["line"]
            if cfg.target_mode in ("cross", "reject"):                          # no target price: what ends the trade (for the alerts)
                trade["exit_on"] = "the next EMA 9/21 crossover" if cfg.target_mode == "cross" else "a rejection at support / resistance"
            if vwma:
                trade["exit_on"] = "a candle closing past the VWMA"
            if "sr_rule" in sig:
                trade["rule"] = sig["sr_rule"]
            if fib:
                trade["rule"] = sig["fib_rule"]
                trade["t1"], trade["t1_t"] = round(sig["t1"], 2), half_t
                zones += fib_ext.zones(sig, exit_c["t"])
            row["trade"] = row["trade"] or trade
            row["trades"].append(trade)
            trades.append(trade)
            free_from = exit_c["t"]
            if len(row["trades"]) >= cfg.max_trades:
                break
        out_days.append(row)
    return {"days": out_days, "trades": trades, "zones": zones}


def structure_ok(bars: list, d: int) -> bool:
    """The swing structure up to the signal candle: a CE needs the latest swing low higher than the one before it, a PE the latest swing high lower.
    A swing is confirmed by the two candles on each side, so nothing after the signal candle is read. Fewer than two swings: no."""
    side = "l" if d > 0 else "h"
    found: list = []
    for j, price in doc_strategies.swings(bars, side):
        if found and price == found[-1][1] and j - found[-1][0] <= 2:            # one flat top / bottom, not two swings
            found[-1] = (j, price)
            continue
        found.append((j, price))
    return len(found) >= 2 and d * (found[-1][1] - found[-2][1]) > 0


def doc_day(cfg: Settings, und: str, day: dt.date, today: list, before: list, lot: int, spread_pct: float, is_index: bool, zones: list) -> list:
    """One session of a strategy-sheet strategy (doc_strategies.py), in the engine's trade shape. One position at a time, at most max_trades."""
    key = cfg.strategy
    ks = scale(und, today[0]["o"], cfg) if today else 1.0
    sigs, band = doc_strategies.signals(key, today, before, ks, cfg.doc_swing, cfg.doc_sd, und != cs.UNDERLYING, cfg.doc_half, flip=cfg.doc_flip, near=cfg.doc_near)
    on = doc_strategies.conditions(key, cfg.doc_flip)
    first_min, last_min = (int(t[:2]) * 60 + int(t[3:]) for t in (cfg.first_entry, cfg.last_signal))
    out, free_from, d = [], 0, doc_strategies.DIRS[key]
    if cfg.stop_mode == "points":
        on = on - {"close"}                                                    # a fixed stop is a price: out as soon as it is touched
    for sig in sigs:
        n = sig["i"] + 1
        if len(out) >= cfg.max_trades or n >= len(today):
            break
        price = sig.get("entry", today[n]["o"])                                # 13 names its own entry; the rest fill at the next open
        if cfg.stop_mode == "points":                                          # a fixed stop from the fill instead of the sheet's
            sig = {**sig, "stop": price - d * cfg.stop_pts * ks}
        if cfg.target_mode == "points" and cfg.target_pts > 0:                 # a fixed target from the fill instead of the sheet's targets
            sig = {**{k: v for k, v in sig.items() if k != "band_target"}, "t1": None, "target": price + d * cfg.target_pts * ks}
        if sig["t"] < free_from or _minute(sig) > last_min or _minute(today[n]) < first_min or d * (price - sig["stop"]) <= 0:
            continue
        if cfg.doc_max_stop > 0 and abs(price - sig["stop"]) > cfg.doc_max_stop * ks:          # the sheet's risk check
            continue
        if cfg.swing_on and not structure_ok(before + [c for c in today if c["t"] <= sig["t"]], d):
            continue
        w = doc_strategies.walk(key, sig, today, band, cfg.doc_trail, on)
        entry, held, tgt = w["entry"], (w["exit_t"] - w["entry_t"]) / 86400, w["target"]
        trade = {"day": day.isoformat(), "dir": d, "signal_t": sig["t"], "breakout_t": None, "entry_t": w["entry_t"], "entry": round(entry, 2), "stop": round(sig["stop"], 2),
                 "target": round(tgt, 2) if tgt is not None else None, "risk": round(abs(entry - sig["stop"]), 2), "exit_t": w["exit_t"], "exit": round(w["exit"], 2), "why": w["why"],
                 "exit_stop": round(w["stop"], 2), "close_stop": "close" in on, "points": round(w["points"], 2), "pct": round(w["points"] / entry * 100, 3),
                 "pnl": round(option_pnl(w["points"], entry, held, is_index, lot, spread_pct), 2)}
        if w["t1"] is not None:
            trade["t1"], trade["t1_t"] = round(w["t1"], 2), w["t1_t"]
        if key in doc_strategies.EXIT_ON:
            trade["exit_on"] = doc_strategies.EXIT_ON[key]
        if "leg" in sig:
            zones += doc_strategies.zones(sig, w["exit_t"])
        out.append(trade)
        free_from = w["exit_t"]
    return out


def own_day(cfg: Settings, und: str, day: dt.date, today: list, before: list, lot: int, spread_pct: float, is_index: bool, zones: list = None) -> list:
    """One session of one of the owner's strategies (own_strategies.py), in the engine's trade shape. One position at a time, at most max_trades."""
    sigs, vwap = own_strategies.signals(cfg.strategy, today, before, und != cs.UNDERLYING, cfg.own_pa_entry, cfg.own_retest,
                                       cfg.own_max_away * (scale(und, today[0]["o"], cfg) if today else 1.0), cfg.own_skip_shapes, 0.0 if und == "SENSEX" else cfg.own_vol, cfg.own_colour, cfg.own_body, cfg.own_reverse, cfg.own_buffer, cfg.own_inside)      # no Sensex future to read volume from
    ks = scale(und, today[0]["o"], cfg) if today else 1.0
    first_min, last_min = (int(t[:2]) * 60 + int(t[3:]) for t in (cfg.first_entry, cfg.last_signal))
    out, free_from = [], 0
    for sig in sigs:
        d, n = sig["d"], sig.get("n", sig["i"] + 1)
        at_close = sig["at_close"]                                             # in at the signal candle's own close, not the next open
        if len(out) >= cfg.max_trades:
            break
        if n >= len(today) and not at_close:
            break
        if cfg.own_break and cfg.strategy in ("r_cpr", "r_pivot"):
            sig = own_strategies.breakout_entry(sig, today, vwap)
            if sig is None:                                                    # the high / low was not crossed (or not yet)
                continue
            at_close, n = False, sig["n"]
        price = today[sig["i"]]["c"] if at_close else sig.get("price", today[n]["o"])
        entry_minute = _minute(sig) + (today[1]["t"] - today[0]["t"] if len(today) > 1 else 300) // 60 if at_close else _minute(today[n])
        if sig["t"] < free_from or _minute(sig) > last_min or entry_minute < first_min:
            continue
        if cfg.stop_mode == "points":
            stop = price - d * cfg.stop_pts * ks
        else:
            stop = sig["stop"]                                                 # None: a stop on a close (VWAP, or r_pivot's crossover candle)
            if d * (price - (sig.get("close_level", vwap[sig["i"]]) if stop is None else stop)) <= 0:    # already past the stop
                continue
        if cfg.strategy == "r_orb" and cfg.own_sr_near > 0:                    # turning points from before the breakout, so its own pullback is not one
            if swing_near(before + today[:sig["cross"]], price, d, cfg.own_sr_near * ks) is not None:
                continue
        if cfg.strategy == "r_orbx" and stop is not None:                      # 1R and 2R of the stop actually used
            sig = {**sig, "r1": price + abs(price - stop) * d, "r2": price + 2 * abs(price - stop) * d}
        if cfg.target_mode == "points":
            t1, target = None, price + d * cfg.target_pts * ks
        else:
            t1, target = own_strategies.targets(sig, price, cfg.own_half)
        lock = price + d * cfg.target_pts * ks if cfg.target_mode == "lock" else None
        w = own_strategies.walk(sig, today, vwap, stop, t1, target, cfg.own_trail, cfg.own_pa_exit, lock=lock)
        entry, held = w["entry"], (w["exit_t"] - w["entry_t"]) / 86400
        first_stop = sig.get("close_level", vwap[sig["i"]]) if stop is None else stop
        trade = {"day": day.isoformat(), "dir": d, "signal_t": sig["t"], "breakout_t": None, "entry_t": w["entry_t"], "entry": round(entry, 2), "stop": round(first_stop, 2),
                 "target": round(target, 2) if target is not None else None, "risk": round(abs(entry - first_stop), 2), "exit_t": w["exit_t"], "exit": round(w["exit"], 2), "why": w["why"],
                 "exit_stop": round(w["stop"], 2), "close_stop": stop is None, "full_stop": stop is None and bool(sig.get("full")), "at_close": at_close, "points": round(w["points"], 2), "pct": round(w["points"] / entry * 100, 3),
                 "pnl": round(option_pnl(w["points"], entry, held, is_index, lot, spread_pct), 2)}
        if t1 is not None:
            trade["t1"], trade["t1_t"] = round(t1, 2), w["t1_t"]
        out.append(trade)
        if zones is not None:                                                  # r_smc: the drawing of each setup that was traded
            zones += sig.get("zones", [])
        free_from = w["exit_t"]
    return out


def ce_day(cfg: Settings, und: str, day: dt.date, today: list, flips: dict, lot: int, spread_pct: float, is_index: bool) -> list:
    """One session of S8 (chandelier.py), in the engine's trade shape."""
    out = []
    for w in chandelier.day_trades(cfg, today, [flips[c["t"]] for c in today], scale(und, today[0]["o"], cfg)):
        entry, at = w["entry"], w["targets"]
        trade = {"day": day.isoformat(), "dir": w["d"], "signal_t": w["sig"]["t"], "breakout_t": None, "entry_t": w["entry_t"], "entry": round(entry, 2), "stop": round(w["first_stop"], 2),
                 "target": round(at[-1][0], 2) if at else None, "risk": round(abs(entry - w["first_stop"]), 2), "exit_t": w["exit_t"], "exit": round(w["exit"], 2), "why": w["why"],
                 "exit_stop": round(w["stop"], 2), "close_stop": False, "full_stop": False, "at_close": False, "points": round(w["points"], 2), "pct": round(w["points"] / entry * 100, 3),
                 "pnl": round(option_pnl(w["points"], entry, (w["exit_t"] - w["entry_t"]) / 86400, is_index, lot, spread_pct), 2), "parts": w["parts"]}
        trade["plan"] = chandelier.levels(entry, w["d"] * abs(entry - w["first_stop"]), at, cfg)
        if len(at) > 1:
            trade.update(t1=round(at[0][0], 2), t1_t=w["parts"][0]["t"] if w["parts"] else None, book=chandelier.booking(at) + (", stop to the entry after the first" if cfg.ce_be else ""))
        if len(at) > 2:
            trade["t2"] = round(at[1][0], 2)
        if not at and cfg.ce_flip:
            trade["exit_on"] = "the trend turning"
        out.append(trade)
    return out


def summarise(trades: list) -> dict:
    n = len(trades)
    pnl = [t["pnl"] for t in trades]
    pts = [t["points"] for t in trades]
    wins = [x for x in pnl if x > 0]
    gw, gl = sum(wins), -sum(x for x in pnl if x <= 0)
    eq = peak = dd = 0.0
    for t in sorted(trades, key=lambda t: t["exit_t"]):
        eq += t["pnl"]
        peak = max(peak, eq)
        dd = min(dd, eq - peak)
    days: dict = {}
    for t in trades:
        days[t.get("day") or t["exit_t"] // 86400] = days.get(t.get("day") or t["exit_t"] // 86400, 0.0) + t["pnl"]
    sharpe = None
    if len(days) > 1:
        mean = sum(days.values()) / len(days)
        sd = (sum((x - mean) ** 2 for x in days.values()) / (len(days) - 1)) ** 0.5
        sharpe = round(mean / sd * 252 ** 0.5, 2) if sd else None                 # daily results of the days traded, a year of 252
    return {"sharpe": sharpe, "n": n, "pnl": round(sum(pnl), 2), "avg": round(sum(pnl) / n, 2) if n else 0, "win": round(len(wins) / n * 100, 1) if n else 0,
            "pf": round(gw / gl, 2) if gl else None, "points": round(sum(pts), 2), "avg_points": round(sum(pts) / n, 2) if n else 0,
            "avg_pct": round(sum(t["pct"] for t in trades) / n, 3) if n else 0, "max_dd": round(dd, 2),
            "stops": sum(1 for t in trades if t["why"].startswith("SL")), "squareoffs": sum(1 for t in trades if t["why"] == "15:15"), "targets": sum(1 for t in trades if t["why"] == "Target"),
            "trails": sum(1 for t in trades if t["why"] == "Trail stop")}


def group(trades: list, key: Callable) -> list:
    m: dict = {}
    for t in trades:
        m.setdefault(key(t), []).append(t)
    return [{"key": k, **summarise(v)} for k, v in sorted(m.items())]


def by_rule(trades: list) -> list:
    """vwap_sr: Rule 1 and Rule 2 apart (empty for the other strategies)."""
    return group([t for t in trades if t.get("rule")], lambda t: f"Rule {t['rule']}")


# ───────────── endpoints ─────────────
FUTURE_DAYS = 120                  # the current index future has traded for about three months
_volume_cache: dict = {}           # (future, interval, days) -> (half-minute, {candle time: volume})


def needs_volume(cfg) -> bool:
    """Whether a strategy reads volume, which an index only has through its future."""
    return cfg.strategy == "vwma" or cfg.strategy.startswith("doc_gap") or (cfg.strategy == "r_orb" and cfg.own_vol > 0)


_older: dict = {}                  # (symbol, days) -> (day fetched, time fetched, 5-minute candles of finished days)


async def _older_candles(sym: str, days: int) -> list:
    """5-minute candles of the last `days` days without today, asked once a day (after a failure: again in five minutes)."""
    now = autotrader.now_ist()
    hit = _older.get((sym, days))
    if hit and hit[0] == now.date() and (hit[2] or time.time() - hit[1] < 300):
        return hit[2]
    got = [c for c in await _candles(sym, days) if cs._ist(c).date() < now.date()]
    if len(_older) > 30:
        _older.clear()
    _older[(sym, days)] = (now.date(), time.time(), got)
    return got


async def settle(candles: list, sym: str, cfg, tf: int) -> list:
    """S8 only: its bands and the higher timeframe's EMA need more history than one or two weeks of long candles. The candles with older ones put before them
    (5 minutes and up), each with "he", the higher timeframe's EMA. Every other strategy gets its candles back as they are."""
    if cfg.strategy != chandelier.KEY or not candles or not hooks["history"]:
        return candles
    if not cfg.ce_htf and tf <= 5 and max(cfg.ce_atr, cfg.ce_adx_len, cfg.ce_filter_len) <= 30:
        return candles
    first = cs._ist(candles[0]).date()
    older = await _older_candles(sym, (autotrader.now_ist().date() - first).days + chandelier.history_days(cfg, tf))
    if tf >= 5 and older:
        whole = next((cs._ist(c).date() for c in candles if cs._ist(c).date() > first), first)      # the first day may be cut
        candles = resample([c for c in older if cs._ist(c).date() < whole], tf, 5) + [c for c in candles if cs._ist(c).date() >= whole]
    if cfg.ce_htf:
        candles = [{**c, "he": x} for c, x in zip(candles, chandelier.htf_ema(candles, older, cfg.ce_htf_tf, cfg.ce_htf_len))]
    return candles


async def index_volume(candles: list, und: str, days: int, interval: str = "5m") -> list:
    """An index has no volume of its own: its candles with the current future's volume added as "fv" (EMA 9 + VWMA 20). Stocks and options come back as they are."""
    fut = hooks["future"](und) if hooks.get("future") else None
    if not fut or not candles or not hooks["history"]:
        return candles
    days = min(days, FUTURE_DAYS)
    key, bucket = (fut, interval, days), int(time.time()) // 30
    hit = _volume_cache.get(key)
    if not hit or hit[0] != bucket:
        got = await (hooks["history"](fut, days) if interval == "5m" else hooks["history"](fut, days, interval)) or []
        hit = (bucket, {c["t"]: c.get("v") or 0 for c in got})
        if got:
            _volume_cache[key] = hit
    return [{**c, "fv": hit[1].get(c["t"], 0)} for c in candles]


def vwma_lines(candles: list) -> list:
    """[{t, fast (9 EMA), slow (20 VWMA)}] for the charts."""
    bars, fast, slow = ema_vwma.lines(candles)
    return [{"t": c["t"], "fast": round(f, 2), "slow": round(s, 2)} for c, f, s in zip(bars, fast, slow)]


async def _candles(sym: str, days: int, interval: str = "5m") -> list:
    if not hooks["history"]:
        raise HTTPException(status_code=503, detail="Candle source not ready")
    return await (hooks["history"](price_symbol(sym), days) if interval == "5m" else hooks["history"](price_symbol(sym), days, interval)) or []


@router.get("/price")
async def last_price(symbol: str):
    """A symbol's latest 5-minute close: the Backtest page converts between % and the symbol's own points with it."""
    candles = await _candles(symbol, 5)
    if not candles:
        raise HTTPException(status_code=404, detail=f"No price for {symbol}.")
    return {"symbol": symbol, "price": candles[-1]["c"]}


def on_chart(runs: list, tf: int) -> tuple:
    """S8 as TradingView shows it: on the candles of the chart that is open (tf minutes, 0 = not said) and every signal of the day. Its alerts and paper trades
    keep the saved candle size. ([(name, settings, tf)], {"shown", "saved"} when that differs, else None)."""
    if tf not in (1, 3, 5, 15, 60):
        return runs, None
    mine = [r for r in runs if r[1].strategy == chandelier.KEY]
    out = [(n, replace(c, max_trades=1000), tf) if c.strategy == chandelier.KEY else (n, c, t) for n, c, t in runs]
    saved = sorted({t for _, _, t in mine if t != tf})
    return out, {"shown": tf, "saved": saved} if saved else None


@router.get("/history")
async def history(symbol: str, request: Request, days: int = 10, cfg: str = "", tf: int = 0):
    """For the charts: each session's CPR levels, today's pivots (the pre-market numbers) and the trades of the symbol's strategies (none when none is
    applied or chosen). days = calendar days of candles (max 60). cfg = one strategy's settings (JSON, the Backtest page's names, with "name") to show
    instead; "kinds" names the strategies shown. tf = the chart's candles in minutes (on_chart)."""
    import premarket
    picked = None
    if cfg:
        try:
            given = json.loads(cfg) if len(cfg) <= 6000 else None
            name = str(given.pop("name", "") or given.get("strategy", "cpr"))[:60]
            keys = set(BacktestReq.model_fields) - {"symbols", "start", "end", "option_mode", "contracts", "sectors", "sector_list"}
            today_d = autotrader.now_ist().date()
            picked = (name, BacktestReq(symbols=[symbol], start=today_d, end=today_d, **{k: v for k, v in given.items() if k in keys}))
        except Exception:
            raise HTTPException(status_code=422, detail="These strategy settings cannot be read.")
    days = max(3, min(60, days))
    und = autotrader.underlying_of(symbol) or symbol.strip().upper()
    candles = await _candles(symbol, days + 5)
    if not candles:
        raise HTTPException(status_code=503, detail=f"No 5-minute candles for {symbol}")
    lot = (hooks["lot"](und) if hooks["lot"] else None) or 1
    contract = autotrader.underlying_from_contract(symbol.replace(" ", "")) is not None          # an option's own chart: levels only
    pool = getattr(request.app.state, "pool", None)
    runs = [] if contract else [(picked[0], picked[1].settings(), picked[1].tf)] if picked else await hooks["active"](pool, und) if hooks["active"] and pool else []
    if runs and hooks["allowed"] and not hooks["allowed"](und):                              # a stock: levels only
        runs = []
    if runs and not picked:                                                    # the strategies applied live: as the alerts see them, every signal of the day (its own "trades a day" is for backtests)
        runs = [(n, replace(c, max_trades=1000), tf) for n, c, tf in runs]
    runs, other_tf = on_chart(runs, tf)
    r = simulate(candles, und, lot)
    if runs:
        trades, zones, by_tf, vwma, bands = [], [], {5: candles}, None, None
        for name, cfg, tf in runs:
            if tf not in by_tf:                                           # 1 and 3-minute candles are Angel's own; 1-minute ones for a week only (they are many)
                got_c = await _candles(symbol, min(days, 7) + 5 if tf == 1 else days + 5, f"{tf}m") if tf in (1, 3) else candles
                by_tf[tf] = got_c if tf in (1, 3) or tf == 5 else resample(got_c, tf, 5)
            bars = by_tf[tf]
            if needs_volume(cfg) and bars:
                if tf in (1, 3):
                    bars = await index_volume(bars, und, days + 5, f"{tf}m")
                else:                                                     # 5-minute volume, then built up to the timeframe like the candles
                    bars = resample(await index_volume(candles, und, days + 5), tf, 5)
                if cfg.strategy == "vwma":
                    vwma = vwma or {"tf": tf, "points": vwma_lines(bars)}
            since = cs._ist(bars[0]).date() if bars else None
            bars = await settle(bars, symbol, cfg, tf)
            if cfg.strategy == chandelier.KEY and bars and bands is None:
                bands = {"tf": tf, "points": [p for p in await asyncio.to_thread(chandelier.points, bars, cfg) if p["t"] >= candles[0]["t"]]}
            got = await asyncio.to_thread(simulate, bars, und, lot, 0.0, since, None, cfg) if bars else {"trades": []}
            trades += [{**t, "strategy": name} for t in got["trades"]]
            zones += got.get("zones", [])
        r = {"days": [{**d, "trade": None} for d in r["days"]], "trades": sorted(trades, key=lambda t: t["signal_t"]), "zones": zones, "vwma": vwma, "bands": bands}
    else:                                                                  # nothing applied: levels yes, trades no
        r = {"days": [{**d, "trade": None} for d in r["days"]], "trades": []}
    today = await premarket.day_levels(price_symbol(symbol), autotrader.now_ist().date(), hooks["history"])
    return {"symbol": symbol, "strategy": ", ".join(n for n, _, _ in runs) or None, "kinds": sorted({c.strategy for _, c, _ in runs}), "today": today, "other_tf": other_tf, **r}


class BacktestReq(BaseModel):
    symbols: list[str] = Field(default_factory=list, max_length=20)
    option_mode: Literal["", "premium", "chart"] = ""                         # the Option chain tab (option_backtest.py); "": the Stocks tab
    strike_offset: int = Field(default=0, ge=-10, le=10)                      # "premium": strikes out of the money (negative: in the money)
    contracts: list[str] = Field(default_factory=list, max_length=4)          # "chart": the option symbols whose own candles are tested
    start: dt.date
    end: dt.date
    spread_pct: float = Field(default=0.5, ge=0, le=10)
    unit: Literal["pts", "pct", "own"] = "pts"
    stop_mode: Literal["sweep", "points", "vwap", "rule"] = "sweep"
    exit_levels: Literal["strategy", "option_day"] = "strategy"              # Option chain tab: option_day = the option's own day low / high (option_backtest.py)
    buffer: float = Field(default=cs.BUFFER, ge=0, le=200)
    min_risk: float = Field(default=cs.MIN_RISK, ge=0, le=1000)
    max_risk: float = Field(default=cs.MAX_RISK, gt=0, le=2000)
    stop_pts: float = Field(default=30.0, gt=0, le=2000)
    target_mode: Literal["none", "points", "rr", "level", "sr", "turn", "rule", "cross", "reject", "lock"] = "points" if cs.TARGET_PTS else "none"
    target_min: float = Field(default=30.0, gt=0, le=5000)
    target_pts: float = Field(default=cs.TARGET_PTS or 40.0, gt=0, le=5000)
    target_rr: float = Field(default=2.0, gt=0, le=20)
    room_min: float = Field(default=cs.ROOM_MIN, ge=0, le=1000)
    trail_mode: Literal["none", "breakeven", "trail"] = "none"
    trail_trigger: float = Field(default=40.0, gt=0, le=5000)
    trail_gap: float = Field(default=30.0, gt=0, le=5000)
    reject_on: bool = False
    reject_near: float = Field(default=10.0, ge=0, le=1000)
    entry: Literal["signal", "rejection", "structure"] = "signal"
    rej_wait: int = Field(default=12, ge=1, le=60)
    rej_wick: float = Field(default=1.0, ge=0, le=10)
    max_trades: int = Field(default=1, ge=1, le=10)
    candle: Literal["any", "match"] = "any"
    strategy: Literal["cpr", "vwap", "cpr_vwap", "cpr_vwap_late", "cpr_vwap_rules", "vwap_early", "vwap_simple", "cpr_vwap_ab", "vwap_trendline", "vwap_sr", "vwap_sr_cpr", "vwap_sr_stock", "smc", "liq", "ema", "vwma", "fib", "doc_gap_ce", "doc_gap_pe", "doc_fibpb_ce", "doc_fibpb_pe", "doc_failfib_pe", "doc_failfib_ce", "doc_e9v_ce", "doc_e9v_pe", "doc_band_ce", "doc_band_pe", "doc_brej_pe", "doc_brej_ce", "doc_pivot_pe", "r_cpr", "r_pivot", "r_smc", "r_orb", "r_cprorb", "r_levels", "r_orbx", "r_ce"] = "cpr"
    ce_atr: int = Field(22, ge=1, le=500)
    ce_mult: float = Field(3.0, ge=0.1, le=20)
    ce_close: bool = True
    ce_htf: bool = False
    ce_htf_tf: Literal[15, 30, 60, 120, 240, 1440] = 240
    ce_htf_len: int = Field(63, ge=1, le=200)
    ce_adx: bool = False
    ce_adx_min: float = Field(20.0, ge=0, le=100)
    ce_adx_len: int = Field(14, ge=1, le=200)
    ce_filter: Literal["none", "kalman", "llama"] = "none"
    ce_filter_len: int = Field(20, ge=1, le=200)
    ce_stop: Literal["atr", "line", "both"] = "atr"
    ce_sl: float = Field(1.0, ge=0.1, le=20)
    ce_tp1: float = Field(1.0, ge=0.1, le=50)
    ce_tp2: float = Field(2.0, ge=0.1, le=50)
    ce_tp3: float = Field(3.0, ge=0.1, le=50)
    ce_book: Literal["half", "thirds", "tp1", "tp2", "tp3", "none"] = "half"
    ce_be: bool = True
    ce_flip: bool = True
    ce_wm: bool = False
    ce_wm_tol: float = Field(0.75, ge=0, le=10)
    ce_wm_height: float = Field(1.0, ge=0, le=20)
    ce_wm_wait: int = Field(15, ge=1, le=100)
    ce_wm_recent: int = Field(10, ge=0, le=100)
    ce_conf: bool = False
    ce_conf_pct: float = Field(50.0, ge=1, le=100)
    ce_conf_at: Literal["line", "close"] = "line"
    ce_conf_wait: int = Field(5, ge=1, le=100)
    ce_near: bool = False
    ce_near_atr: float = Field(0.25, ge=0, le=10)
    ce_near_by: Literal["clear", "close"] = "clear"
    ce_near_wait: int = Field(10, ge=1, le=100)
    ce_wide: float = Field(0.0, ge=0, le=50)
    smc_entry: Literal["choch", "all", "ob"] = "choch"
    smc_buffer: float = Field(default=5.0, ge=0, le=500)
    ema_buffer: float = Field(default=1.0, ge=0, le=500)
    vwma_buffer: float = Field(default=10.0, ge=0, le=500)
    fib_leg: float = Field(default=80.0, ge=0, le=5000)
    fib_buffer: float = Field(default=10.0, ge=0, le=500)
    fib_near_on: bool = False
    fib_near: float = Field(default=10.0, ge=0, le=500)
    fib_one_side: bool = True
    doc_sd: float = Field(default=2.0, ge=0.5, le=4)
    doc_swing: float = Field(default=3.0, ge=0, le=20)
    doc_trail: bool = False
    doc_half: bool = True
    doc_flip: str = Field(default="", max_length=200)
    own_max_away: float = Field(50.0, ge=0, le=5000)
    own_retest: bool = True
    own_skip_shapes: bool = True
    own_break: bool = True
    own_vol: float = Field(1.5, ge=0, le=20)
    own_body: bool = True
    own_reverse: bool = True
    own_buffer: float = Field(0.2, ge=0, le=5)
    own_inside: bool = True
    own_colour: bool = True
    own_sr_near: float = Field(30.0, ge=0, le=5000)
    own_pa_entry: bool = True
    own_pa_exit: bool = True
    own_trail: bool = False
    own_half: bool = True
    doc_max_stop: float = Field(default=0.0, ge=0, le=5000)
    doc_near: float = Field(default=10.0, ge=0, le=500)
    liq_entry: Literal["fvg", "ob", "either"] = "either"
    liq_gap: float = Field(default=3.0, ge=0, le=500)
    liq_buffer: float = Field(default=5.0, ge=0, le=500)
    liq_wait: int = Field(default=12, ge=3, le=60)
    liq_mss: bool = True
    liq_vwap: bool = False
    liq_gap_open: bool = False
    sr_rules: Literal["both", "1", "2"] = "both"
    sr_skip: float = Field(default=0.0, ge=0, le=100)
    sr_floor: float = Field(default=0.3, gt=0, le=5)
    sr_target_r: float = Field(default=2.0, ge=1, le=10)
    sr_room: float = Field(default=20.0, gt=0, le=5000)
    sr_fixed: float = Field(default=100.0, gt=0, le=5000)
    trend_swing: int = Field(default=2, ge=1, le=10)
    cpr_side: Literal["close", "vwap"] = "close"
    sectors: Literal["off", "all", "two"] = "off"
    sector_list: list[str] = Field(default_factory=lambda: list(TOP3), min_length=1, max_length=8)
    last_signal: str = Field(default="14:30", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    vwap_entry: Literal["hl", "rejection", "either"] = "either"
    vwap_stop: float = Field(default=25.0, gt=0, le=2000)
    vwap_pullback: Literal["beyond", "any"] = "beyond"
    early_cross: float = Field(default=15.0, ge=0, le=2000)
    early_chop: int = Field(default=2, ge=1, le=12)
    early_flat: float = Field(default=8.0, ge=0, le=2000)
    early_reverse: Literal["on", "off"] = "on"
    late_move: float = Field(default=40.0, gt=0, le=2000)
    first_entry: str = Field(default="09:30", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    near_on: bool = False
    near_pts: float = Field(default=20.0, ge=0, le=2000)
    swing_on: bool = False
    r2_on: bool = False
    r2_pts: float = Field(default=25.0, ge=0, le=2000)
    flat_on: bool = False
    flat_near: float = Field(default=15.0, ge=0, le=2000)
    flat_move: float = Field(default=5.0, ge=0, le=2000)
    simple_gap: float = Field(default=50.0, ge=0, le=2000)
    rules_move: float = Field(default=50.0, ge=0, le=2000)
    rules_early: float = Field(default=30.0, ge=0, le=2000)
    rules_break: int = Field(default=3, ge=0, le=60)
    rules_hammer: float = Field(default=2.0, ge=0, le=20)
    rules_move_on: bool = True
    rules_early_on: bool = True
    rules_break_on: bool = True
    rules_hammer_on: bool = True
    lots: int = Field(default=1, ge=1, le=100)                              # lots a trade
    lot_qty: int = Field(default=0, ge=0, le=100000)                         # 0: the exchange lot size
    tf: Literal[1, 3, 5, 10, 15, 30, 60] = 5                                       # candle minutes (5 = the strategy)

    @model_validator(mode="after")
    def _targets_in_order(self):
        used = [getattr(self, f"ce_tp{k}") for k, _ in chandelier.BOOK[self.ce_book]]
        if self.strategy == chandelier.KEY and self.target_mode == "rule" and used != sorted(set(used)):
            raise ValueError("Chandelier Exit: each target must be farther than the one before it.")
        return self

    def settings(self) -> Settings:
        return Settings(**{f: getattr(self, f) for f in Settings.__dataclass_fields__})


job: dict = {"running": False, "progress": "", "result": None, "error": None, "started": None}
charts: dict = {}           # the last run's candles per symbol (not part of the job: /backtest/status stays small), for /backtest/day


async def _run(req: BacktestReq) -> None:
    job.update(running=True, progress="starting", result=None, error=None, started=time.time())
    try:
        today = autotrader.now_ist().date()
        days = min(1500, (today - req.start).days + 7)
        per, all_trades, missing, lots_used = {}, [], [], {}
        data_to = 0                                                             # the newest candle tested (so the page can say how far today got)
        volume_from = {}                                                        # vwma on an index: the first day the future has volume
        charts.clear()
        if req.option_mode == "chart":
            job["result"] = await option_backtest.run_chart(req, job, charts)
            job["progress"] = "done"
            return
        gate = None
        if req.sectors != "off":
            stocks = {}
            names = list(dict.fromkeys(req.sector_list))
            syms = [sym for n in names for sym in SECTORS[n]]
            for j, s in enumerate(syms):
                job["progress"] = f"Loading 5-minute candles for the sector check: {s} ({j + 1} of {len(syms)})"
                got = await _candles(s, days)
                if got:
                    stocks[s] = got
                await asyncio.sleep(1.0)
            gate = sector_gate(stocks, len(names) if req.sectors == "all" else max(1, len(names) - 1), req.tf * 60, names)
        if req.option_mode == "premium":
            job["result"] = await option_backtest.run_premium(req, job, charts, gate)
            job["progress"] = "done"
            return
        for k, sym in enumerate(req.symbols):
            fine = req.tf in (1, 3)                                             # Angel's own 1 / 3-minute candles (the rest are built from 5-minute ones)
            job["progress"] = f"Loading {req.tf if fine else 5}-minute candles: {sym} ({k + 1} of {len(req.symbols)}){', long ranges take about a minute each' if days > 90 else ''}"
            und = autotrader.underlying_of(sym) or sym.strip().upper()
            candles = await _candles(sym, days, f"{req.tf}m" if fine else "5m")
            if not candles:
                missing.append(sym)
                continue
            lot = req.lot_qty or (hooks["lot"](und) if hooks["lot"] else None) or 1
            qty = lot * req.lots
            if needs_volume(req):
                candles = await index_volume(candles, und, days, f"{req.tf}m" if fine else "5m")
                first = next((c for c in candles if ema_vwma.volume(c)), None)
                if req.strategy == "vwma" and ("fv" in candles[0] or first is None):                          # an index: from when there is volume to work with (None: never)
                    volume_from[sym] = cs._ist(first).date().isoformat() if first else None
            bars = resample(candles, req.tf, req.tf if req.tf in (1, 3) else 5)
            bars = await settle(bars, sym, req, req.tf)
            r = await asyncio.to_thread(simulate, bars, und, qty, req.spread_pct, req.start, req.end, req.settings(), gate)
            data_to = max([data_to] + [c["t"] for c in bars if cs._ist(c).date() <= req.end])
            charts[sym] = {"bars": bars, "levels": {d["day"]: d["levels"] for d in r["days"]}, "weighted": und != cs.UNDERLYING, "tf": req.tf, "strategy": req.strategy, "zones": r.get("zones"), "und": und, "cfg": req.settings()}
            for t in r["trades"]:
                t["sym"], t["lot"], t["lots"], t["qty"] = sym, lot, req.lots, qty
            per[sym] = summarise(r["trades"])
            lots_used[sym] = {"lot": lot}
            all_trades += r["trades"]
            await asyncio.sleep(1.0)
        all_trades.sort(key=lambda t: t["entry_t"])
        job["result"] = {"summary": summarise(all_trades), "by_symbol": [{"key": s, **v} for s, v in per.items()],
                         "by_month": group(all_trades, lambda t: t["day"][:7]), "by_side": group(all_trades, lambda t: "BUY CE" if t["dir"] > 0 else "BUY PE"),
                         "by_exit": group(all_trades, lambda t: t["why"]), "by_rule": by_rule(all_trades), "trades": all_trades, "missing": missing,
                         "params": {"symbols": req.symbols, "sector_list": req.sector_list, "start": req.start.isoformat(), "end": req.end.isoformat(), "spread_pct": req.spread_pct, "lots": req.lots, "lot_qty": req.lot_qty, "tf": req.tf,
                                    "lot_sizes": {s: v["lot"] for s, v in lots_used.items()}, "data_to": data_to or None, "volume_from": volume_from, **vars(req.settings())}}
        job["progress"] = "done"
    except HTTPException as e:
        job["error"] = e.detail
    except Exception as e:
        job["error"] = str(e)
    finally:
        job["running"] = False


@router.post("/backtest")
async def backtest(req: BacktestReq):
    import vwap_sr                                                           # it imports this module
    if job["running"]:
        raise HTTPException(status_code=409, detail="A backtest is already running.")
    if req.option_mode == "chart":
        if not req.contracts or not all(option_backtest.SYMBOL_RE.match(c) for c in req.contracts):
            raise HTTPException(status_code=422, detail="Pick an option contract (expiry, strike, CE or PE).")
    elif not req.symbols:
        raise HTTPException(status_code=422, detail="Add at least one symbol.")
    if req.option_mode and req.tf != 5 and not (req.strategy in vwap_sr.STRATEGIES and req.tf == 1):
        raise HTTPException(status_code=422, detail="The option backtest uses 5-minute candles.")
    if any(n not in SECTORS for n in req.sector_list):
        raise HTTPException(status_code=422, detail=f"Sectors: pick from {', '.join(SECTORS)}.")
    if req.stop_mode == "vwap" and req.strategy == "cpr":
        raise HTTPException(status_code=422, detail="The VWAP stop is for the VWAP strategies.")
    if req.strategy == "ema" and req.target_mode not in ("cross", "points", "reject"):
        raise HTTPException(status_code=422, detail="EMA 9/21: target the next crossover, fixed points or a rejection.")
    if req.strategy != "ema" and req.target_mode in ("cross", "reject"):
        raise HTTPException(status_code=422, detail="The crossover and rejection targets are for EMA 9/21.")
    if req.strategy == "smc" and req.target_mode == "rule":
        raise HTTPException(status_code=422, detail="Smart Money Concepts has no target of its own: pick a multiple of the risk, points or levels.")
    if (req.stop_mode == "rule" and req.strategy not in ("smc", "ema", "vwma") or req.target_mode == "rule") and req.strategy not in (*vwap_sr.STRATEGIES, "liq", "fib", *doc_strategies.NAMES, *own_strategies.NAMES):
        raise HTTPException(status_code=422, detail="The rule's own stop and target are for VWAP + support / resistance.")
    if req.stop_mode == "sweep" and req.min_risk > req.max_risk:
        raise HTTPException(status_code=422, detail="The least stop must not be more than the widest stop.")
    if req.target_mode == "lock" and req.strategy not in ("r_cpr", "r_pivot", "r_orb", "r_cprorb", "r_levels", "r_orbx"):
        raise HTTPException(status_code=422, detail="The fixed points + strategy target is for strategies S1, S2, S4, S5 and S6 only.")
    if req.strategy in ("r_orb", "r_cprorb", "r_orbx") and req.tf > 15:
        raise HTTPException(status_code=422, detail="The first 15 minutes need candles of 15 minutes or less.")
    if req.strategy == "r_orbx" and req.tf not in (1, 5):
        raise HTTPException(status_code=422, detail="The first 5-minute candle needs 1 or 5 minute candles.")
    if req.start > req.end:
        raise HTTPException(status_code=422, detail="The start date must be on or before the end date.")
    if req.tf in FINE_DAYS and (autotrader.now_ist().date() - req.start).days > FINE_DAYS[req.tf]:
        raise HTTPException(status_code=422, detail=f"Angel keeps only about {FINE_DAYS[req.tf]} days of {req.tf}-minute candles: pick a start date within the last {FINE_DAYS[req.tf]} days.")
    asyncio.create_task(_run(req))
    return {"started": True}


def day_chart(c: dict, day: str) -> Optional[dict]:
    """One session of a backtest run for the chart: the previous session and this one, this day's levels and VWAP (as the rules computed it)."""
    by = cs.sessions(c["bars"])
    days = sorted(by)
    want = dt.date.fromisoformat(day)
    if want not in by:
        return None
    k = days.index(want)
    total = weight = 0.0
    vwap = []
    for x in by[want]:
        w = (x.get("v") or 1) if c["weighted"] else 1
        total += (x["h"] + x["l"] + x["c"]) / 3 * w
        weight += w
        vwap.append({"t": x["t"], "v": round(total / weight, 2)})
    keep = ("t", "o", "h", "l", "c")
    candles = [{f: x[f] for f in keep} for d in days[max(0, k - 1): k + 1] for x in by[d]]
    ema = None
    if c.get("strategy") == "ema":                                       # the 9 and 21 EMA, computed as the rules did
        bars = [x for d in days[max(0, k - ema_cross.DAYS + 1): k + 1] for x in by[d]]
        fast, slow = ema_cross._lines(bars)
        ema = [{"t": x["t"], "fast": round(f, 2), "slow": round(s, 2)} for x, f, s in zip(bars, fast, slow)][-len(candles):]
    vwma = None
    if c.get("strategy") == "vwma":
        shown = {x["t"] for x in candles}
        vwma = [p for p in vwma_lines([x for d in days[max(0, k - ema_vwma.DAYS + 1): k + 1] for x in by[d]]) if p["t"] in shown]
    zones = [z for z in c.get("zones") or () if dt.datetime.fromtimestamp(z.get("t") or z["from"], autotrader.IST).date() == want]
    explain = None
    cfg = c.get("cfg")
    if cfg is not None and cfg.strategy in doc_strategies.NAMES:             # the strategy sheet: its lines and rule steps
        before = [x for d in days[max(0, k - 3): k] for x in by[d]]
        explain = doc_strategies.explain(cfg.strategy, by[want], before, scale(c["und"], by[want][0]["o"], cfg), cfg.doc_swing, cfg.doc_sd, c["und"] != cs.UNDERLYING, cfg.doc_flip, cfg.doc_half, cfg.doc_near)
    if cfg is not None and cfg.strategy in own_strategies.NAMES:             # the owner's strategies: only the lines their rules use
        if cfg.strategy == chandelier.KEY:
            explain = {"own": True, "vwap": False, "steps": [], "lines": chandelier.drawing([x for d in days[: k + 1] for x in by[d]], cfg, want)}
        else:
            explain = own_strategies.drawing(cfg.strategy, by[want], by[days[k - 1]] if k else [], cfg.target_mode != "points")
    return {"explain": explain, "zones": zones, "ema": ema, "vwma": vwma, "day": day, "prev_day": days[k - 1].isoformat() if k else None, "tf": c["tf"], "levels": c["levels"].get(day),
            "candles": candles, "vwap": vwap}


@router.get("/backtest/day")
async def backtest_day(symbol: str, day: str):
    """The candles behind one day of the last backtest run (the same candles the rules saw), for the trade chart."""
    c = charts.get(symbol)
    if not c:
        raise HTTPException(status_code=404, detail="Run the backtest again to see its charts (the server keeps only the last run).")
    try:
        out = day_chart(c, day)
    except ValueError:
        raise HTTPException(status_code=422, detail="day must be YYYY-MM-DD")
    if not out:
        raise HTTPException(status_code=404, detail=f"No candles for {symbol} on {day}")
    return {"symbol": symbol, **out}


@router.get("/backtest/status")
async def backtest_status():
    return job


# ───────────── saved settings (per user, in app_settings) ─────────────
PRESET_MAX, PRESET_BYTES = 30, 20000


class PresetBody(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    settings: dict


def _preset_key(user: dict) -> str:
    return f"backtest.presets.{user['id']}"


async def _preset_user(request: Request):
    pool = getattr(request.app.state, "pool", None)
    if pool is None:
        raise HTTPException(status_code=503, detail="The database is not connected, so settings cannot be saved.")
    user = await auth.user_for_request(pool, request)
    if not user:
        raise HTTPException(status_code=401, detail="Sign in first.")
    return pool, user


async def _presets(pool, user) -> list:
    try:
        got = json.loads(await auth.get_setting(pool, _preset_key(user), "[]") or "[]")
        return got if isinstance(got, list) else []
    except ValueError:
        return []


def upsert_preset(presets: list, name: str, settings: dict, now: str) -> list:
    """The list with `name` replaced (or added at the top). Pure; raises ValueError when full or too big."""
    name = name.strip()
    if not name:
        raise ValueError("Give the settings a name.")
    if len(json.dumps(settings)) > PRESET_BYTES:
        raise ValueError("These settings are too large to save.")
    rest = [p for p in presets if p.get("name") != name]
    if len(rest) >= PRESET_MAX:
        raise ValueError(f"Up to {PRESET_MAX} saved settings: delete one first.")
    return [{"name": name, "settings": settings, "saved": now}] + rest


@router.get("/defaults")
async def settings_defaults():
    """Every setting's default value, for the Chart page's settings form."""
    return {k: f.default for k, f in BacktestReq.model_fields.items() if isinstance(f.default, (bool, int, float, str))}


@router.get("/presets")
async def list_presets(request: Request):
    pool, user = await _preset_user(request)
    return {"presets": await _presets(pool, user), "hidden": await _hidden(pool, user)}


# ── built-in strategies the user removed from their lists (the Indicator page) ──
class HiddenBody(BaseModel):
    hidden: list[str] = Field(max_length=100)


async def _hidden(pool, user) -> list:
    try:
        got = json.loads(await auth.get_setting(pool, f"backtest.hidden.{user['id']}", "[]") or "[]")
        return [x for x in got if isinstance(x, str)] if isinstance(got, list) else []
    except ValueError:
        return []


@router.put("/hidden")
async def save_hidden(body: HiddenBody, request: Request):
    pool, user = await _preset_user(request)
    out = list(dict.fromkeys(x for x in body.hidden if 0 < len(x) <= 40))
    await auth.set_setting(pool, f"backtest.hidden.{user['id']}", json.dumps(out))
    return {"hidden": out}


@router.put("/presets")
async def save_preset(body: PresetBody, request: Request):
    pool, user = await _preset_user(request)
    try:
        out = upsert_preset(await _presets(pool, user), body.name, body.settings, autotrader.now_ist().strftime("%Y-%m-%d %H:%M"))
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    await auth.set_setting(pool, _preset_key(user), json.dumps(out))
    live = await hooks["saved"](pool, body.name.strip(), body.settings) if hooks.get("saved") else True
    return {"presets": out, "live_updated": bool(live)}


@router.delete("/presets/{name}")
async def delete_preset(name: str, request: Request):
    pool, user = await _preset_user(request)
    out = [p for p in await _presets(pool, user) if p.get("name") != name]
    await auth.set_setting(pool, _preset_key(user), json.dumps(out))
    return {"presets": out}


import option_backtest  # noqa: E402  (at the end: it imports this module)
