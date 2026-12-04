'use strict';
/* The six-part intraday setup (owner's choice, Dec 2026). Pure functions, no DOM, read on the LAST candle with data up to and including it.
 * backend/strategy_vote.py has an exact Python port (tests/test_strategy_parity.py keeps them identical).
 *
 *   emavwap    price above the 9 EMA and the day's VWAP with the 9 EMA rising (bullish); mirror for bearish
 *   rsi        RSI(14) 55-75 bullish, 25-45 bearish (the extremes are not chased)        [scored in strategies.js]
 *   sr         support / resistance: breakout, break-and-retest or rejection of the previous day high/low and swing levels   [sr.js]
 *   pohlc      previous day OHLC: price above the previous day's pivot (H+L+C)/3 AND its close (bullish), below both (bearish)
 *   trendline  lines through the last two swing lows / highs: a fresh break of a falling resistance line or riding a rising support line
 *              in an up-swing (bullish); a fresh break of a rising support line or riding a falling resistance line in a down-swing (bearish)
 *   pattern    double top / bottom breakout, ascending / descending triangle breakout, bull / bear flag breakout, and an engulfing candle
 *              or pin bar at a support / resistance level
 * Each returns {vote: +1 | -1 | 0, reason, ...}. */
import { Indicators } from './indicators.js';
import { vwapIst } from './candles.js';
import { pivots, sessionLevels, avgRange } from './sr.js';

const f2 = x => (Number.isFinite(x) ? x.toFixed(2) : '--');
export const LOOKBACK = 75;          // swing points older than this many candles are ignored (about 3 sessions of 15m, 6 hours of 5m)

/** EMA 9 + VWAP. */
export function emaVwapSignal(candles, i = candles.length - 1) {
  const closes = candles.map(x => x.c), e9 = Indicators.ema(closes, 9), vw = vwapIst(candles)[i], c = candles[i].c;
  if (!(i > 0) || !Number.isFinite(vw)) return { vote: 0, reason: 'Not enough data for EMA 9 / VWAP' };
  const rising = e9[i] > e9[i - 1], falling = e9[i] < e9[i - 1];
  if (c > vw && c > e9[i] && rising) return { vote: 1, reason: `Price ${f2(c)} above VWAP ${f2(vw)} and a rising EMA 9 ${f2(e9[i])}` };
  if (c < vw && c < e9[i] && falling) return { vote: -1, reason: `Price ${f2(c)} below VWAP ${f2(vw)} and a falling EMA 9 ${f2(e9[i])}` };
  return { vote: 0, reason: `Price ${f2(c)}, VWAP ${f2(vw)}, EMA 9 ${f2(e9[i])}: not lined up` };
}

/** Previous day OHLC: pivot and close of the previous session. */
export function pohlcSignal(candles, i = candles.length - 1) {
  const L = sessionLevels(candles, i);
  if (!L) return { vote: 0, reason: 'No previous session in the data', levels: null };
  const P = (L.pdh + L.pdl + L.pdc) / 3, c = candles[i].c;
  const levels = { pdh: L.pdh, pdl: L.pdl, pdc: L.pdc, pivot: P, r1: 2 * P - L.pdl, s1: 2 * P - L.pdh };
  if (c > P && c > L.pdc) return { vote: 1, levels, reason: `Above the previous day's pivot ${f2(P)} and close ${f2(L.pdc)}` };
  if (c < P && c < L.pdc) return { vote: -1, levels, reason: `Below the previous day's pivot ${f2(P)} and close ${f2(L.pdc)}` };
  return { vote: 0, levels, reason: `Between the previous day's pivot ${f2(P)} and close ${f2(L.pdc)}` };
}

/** The last two swing lows and highs within the lookback (pivots confirmed k bars later). */
export function lastSwings(candles, i, k = 3) {
  const pv = pivots(candles, i, k).filter(p => p.idx >= i - LOOKBACK);
  const lows = pv.filter(p => p.type === 'L').slice(-2), highs = pv.filter(p => p.type === 'H').slice(-2);
  return { lows: lows.length === 2 ? lows : null, highs: highs.length === 2 ? highs : null };
}

const lineAt = (a, b, x) => a.price + (b.price - a.price) / (b.idx - a.idx) * (x - a.idx);
/** A close crossed the line on bar i after closing on the other side within the 3 bars before. */
function freshCross(candles, i, valueAt, dir) {
  const v = valueAt(i);
  if (dir > 0 ? !(candles[i].c > v) : !(candles[i].c < v)) return false;
  for (let q = Math.max(0, i - 3); q < i; q++) if (dir > 0 ? candles[q].c <= valueAt(q) : candles[q].c >= valueAt(q)) return true;
  return false;
}

/** Trend lines through the last two swing lows (support) and highs (resistance). */
export function trendlineSignal(candles, i = candles.length - 1, k = 3) {
  const { lows, highs } = lastSwings(candles, i, k);
  const c = candles[i].c;
  const sup = lows && lows[1].price > lows[0].price ? x => lineAt(lows[0], lows[1], x) : null;          // rising support
  const res = highs && highs[1].price < highs[0].price ? x => lineAt(highs[0], highs[1], x) : null;     // falling resistance
  const hh = highs && highs[1].price > highs[0].price, ll = lows && lows[1].price < lows[0].price;
  const votes = [];
  let why = '';
  if (res && freshCross(candles, i, res, 1)) { votes.push(1); why = `Broke above the falling trend line (${f2(res(i))})`; }
  if (sup && freshCross(candles, i, sup, -1)) { votes.push(-1); why = `Broke below the rising trend line (${f2(sup(i))})`; }
  if (!votes.length) {
    if (sup && hh && c > sup(i) && !(res && c < res(i))) { votes.push(1); why = `Riding the rising trend line ${f2(sup(i))} with higher highs`; }
    if (res && ll && c < res(i) && !(sup && c > sup(i))) { votes.push(-1); why = `Under the falling trend line ${f2(res(i))} with lower lows`; }
  }
  if (!votes.length) return { vote: 0, reason: lows || highs ? 'No clear trend line' : 'Not enough swing points for a trend line', support: sup ? sup(i) : null, resistance: res ? res(i) : null };
  if (votes.some(v => v !== votes[0])) return { vote: 0, reason: 'Trend lines conflict', support: sup ? sup(i) : null, resistance: res ? res(i) : null };
  return { vote: votes[0], reason: why, support: sup ? sup(i) : null, resistance: res ? res(i) : null };
}

/** Chart patterns (core intraday set). Returns {vote, kind, reason}. */
export function patternSignal(candles, i = candles.length - 1, k = 3) {
  const none = { vote: 0, kind: null, reason: 'No pattern completed on this candle' };
  if (i < 20) return none;
  const c = candles[i], p = candles[i - 1], atr = avgRange(candles, i), rng = c.h - c.l;
  if (!(atr > 0)) return none;
  const found = [];                                   // [vote, kind, reason]
  const { lows, highs } = lastSwings(candles, i, k);
  const flat = level => () => level;

  // double bottom / top: two swing lows (highs) within half an ATR, at least 5 bars apart, and a fresh close through the neckline between them
  if (lows && Math.abs(lows[1].price - lows[0].price) <= 0.5 * atr && lows[1].idx - lows[0].idx >= 5) {
    let neck = -Infinity;
    for (let q = lows[0].idx; q <= lows[1].idx; q++) neck = Math.max(neck, candles[q].h);
    if (freshCross(candles, i, flat(neck), 1)) found.push([1, 'double bottom', `Double bottom near ${f2(lows[1].price)}: closed above the neckline ${f2(neck)}`]);
  }
  if (highs && Math.abs(highs[1].price - highs[0].price) <= 0.5 * atr && highs[1].idx - highs[0].idx >= 5) {
    let neck = Infinity;
    for (let q = highs[0].idx; q <= highs[1].idx; q++) neck = Math.min(neck, candles[q].l);
    if (freshCross(candles, i, flat(neck), -1)) found.push([-1, 'double top', `Double top near ${f2(highs[1].price)}: closed below the neckline ${f2(neck)}`]);
  }
  // triangles: a flat top with rising lows broken upwards (ascending), a flat bottom with falling highs broken downwards (descending)
  if (highs && lows && Math.abs(highs[1].price - highs[0].price) <= 0.3 * atr && lows[1].price > lows[0].price) {
    const top = Math.max(highs[0].price, highs[1].price) + 0.1 * atr;
    if (freshCross(candles, i, flat(top), 1)) found.push([1, 'ascending triangle', `Ascending triangle: broke the flat top ${f2(top)}`]);
  }
  if (highs && lows && Math.abs(lows[1].price - lows[0].price) <= 0.3 * atr && highs[1].price < highs[0].price) {
    const bot = Math.min(lows[0].price, lows[1].price) - 0.1 * atr;
    if (freshCross(candles, i, flat(bot), -1)) found.push([-1, 'descending triangle', `Descending triangle: broke the flat bottom ${f2(bot)}`]);
  }
  // flags: a pole of at least 2.5 ATR within 6 candles, then 3-8 candles of tight drift that keep at least half the pole, then a close out of the drift
  for (let len = 3; len <= 8; len++) {
    const s = i - len, e = s - 1;                     // consolidation s..i-1, pole ends at e
    if (e - 6 < 0) break;
    let ch = -Infinity, cl = Infinity;
    for (let q = s; q < i; q++) { ch = Math.max(ch, candles[q].h); cl = Math.min(cl, candles[q].l); }
    let poleLo = Infinity, poleHi = -Infinity;
    for (let q = e - 5; q <= e; q++) { poleLo = Math.min(poleLo, candles[q].l); poleHi = Math.max(poleHi, candles[q].h); }
    const upPole = candles[e].c - poleLo, dnPole = poleHi - candles[e].c;
    if (upPole >= 2.5 * atr && ch - cl <= 0.5 * upPole && cl >= candles[e].c - 0.5 * upPole && c.c > ch && p.c <= ch) {
      found.push([1, 'bull flag', `Bull flag: a ${f2(upPole)} pole, then a close above the flag ${f2(ch)}`]); break;
    }
    if (dnPole >= 2.5 * atr && ch - cl <= 0.5 * dnPole && ch <= candles[e].c + 0.5 * dnPole && c.c < cl && p.c >= cl) {
      found.push([-1, 'bear flag', `Bear flag: a ${f2(dnPole)} pole, then a close below the flag ${f2(cl)}`]); break;
    }
  }
  // candles at a level: engulfing or pin bar touching support (bullish) / resistance (bearish)
  if (rng > 0) {
    const L = sessionLevels(candles, i);
    const sup = [], res = [];
    if (L) {
      const P = (L.pdh + L.pdl + L.pdc) / 3;
      sup.push(L.pdl, 2 * P - L.pdh); res.push(L.pdh, 2 * P - L.pdl);
    }
    if (lows) sup.push(lows[0].price, lows[1].price);
    if (highs) res.push(highs[0].price, highs[1].price);
    const body = Math.abs(c.c - c.o), up = c.h - Math.max(c.o, c.c), dn = Math.min(c.o, c.c) - c.l;
    const bullEngulf = p.c < p.o && c.c > c.o && c.c >= p.o && c.o <= p.c;
    const bearEngulf = p.c > p.o && c.c < c.o && c.c <= p.o && c.o >= p.c;
    const hammer = dn >= 2 * body && up <= body && c.c >= c.l + 2 * rng / 3;
    const star = up >= 2 * body && dn <= body && c.c <= c.l + rng / 3;
    const nearSup = sup.find(s => Math.abs(c.l - s) <= 0.3 * atr), nearRes = res.find(r => Math.abs(c.h - r) <= 0.3 * atr);
    if ((bullEngulf || hammer) && nearSup !== undefined) found.push([1, bullEngulf ? 'bullish engulfing at support' : 'hammer at support', `${bullEngulf ? 'Bullish engulfing' : 'Hammer'} at support ${f2(nearSup)}`]);
    if ((bearEngulf || star) && nearRes !== undefined) found.push([-1, bearEngulf ? 'bearish engulfing at resistance' : 'shooting star at resistance', `${bearEngulf ? 'Bearish engulfing' : 'Shooting star'} at resistance ${f2(nearRes)}`]);
  }
  if (!found.length) return none;
  if (found.some(f => f[0] !== found[0][0])) return { vote: 0, kind: null, reason: 'Patterns conflict: ' + found.map(f => f[1]).join(', ') };
  return { vote: found[0][0], kind: found.map(f => f[1]).join(' + '), reason: found.map(f => f[2]).join('; ') };
}
