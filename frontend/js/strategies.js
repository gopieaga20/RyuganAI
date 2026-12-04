'use strict';
/* The strategy vote that turns candles into a BUY CE / BUY PE / WAIT call. Pure functions, no DOM: unit-tested in frontend/tests/strategies.test.mjs;
 * backend/strategy_vote.py is an exact Python port (tests/test_strategy_parity.py).
 *
 * The six-part setup (owner's choice, Dec 2026): EMA 9 + VWAP, RSI, support / resistance, previous day OHLC, trend line, chart pattern (setup.js, sr.js).
 * Call rule "checklist" (default): EMA 9 + VWAP and RSI must point the same way, at least 2 of the other four must agree and none may point the
 * other way. "all" = every switched-on part agrees; "score" = the sum of the votes reaches +-3.
 * The older strategies (EMA 9/21/50 stack, structure BOS/CHoCH, FVG retest, volume push, SMC, news) no longer vote; their code is kept for
 * backtests and chart overlays (smc-structure.js, smc.js). Everything is read on the LAST fully-formed candle only. Backtests have not shown a
 * proven edge for these rules, so the UI labels calls as unproven. */
import { Indicators } from './indicators.js';
import { srSignal } from './sr.js';
import { emaVwapSignal, pohlcSignal, trendlineSignal, patternSignal } from './setup.js';

export const STRATEGIES = [
  { id: 'emavwap',   name: 'EMA 9 + VWAP',                 weight: 1, core: true },
  { id: 'rsi',       name: 'RSI momentum',                  weight: 1, core: true },
  { id: 'sr',        name: 'Support / resistance',          weight: 1 },
  { id: 'pohlc',     name: 'Previous day OHLC',             weight: 1 },
  { id: 'trendline', name: 'Trend line',                    weight: 1 },
  { id: 'pattern',   name: 'Chart pattern',                 weight: 1 },
  { id: 'pcr',       name: 'Put-call ratio (PCR)',          weight: 1, live: true },   // needs the live option chain: left out when there is none
];
export const CORE_IDS = STRATEGIES.filter(s => s.core).map(s => s.id);
export const MIN_ADX = 20;       // below this the market is treated as range-bound: no call
export const CALL_SCORE = 3;     // "score" rule: sum of votes needed for a BUY CE / BUY PE
export const CHECKLIST_MIN = 2;  // "checklist" rule: how many of the non-core parts must agree
export const PCR_BULL = 0.7, PCR_BEAR = 0.5;   // open-interest PCR (owner's levels, Dec 2026): 0.7 or more bullish, under 0.5 bearish, between neutral

/** PCR vote: +1 at or above PCR_BULL, -1 below PCR_BEAR, else 0. */
export function pcrVote(pcr) {
  if (pcr >= PCR_BULL) return { vote: 1, reason: `PCR ${pcr.toFixed(2)}: bullish (${PCR_BULL} or more)` };
  if (pcr < PCR_BEAR) return { vote: -1, reason: `PCR ${pcr.toFixed(2)}: bearish (under ${PCR_BEAR})` };
  return { vote: 0, reason: `PCR ${pcr.toFixed(2)}: balanced` };
}

const f2 = x => (Number.isFinite(x) ? x.toFixed(2) : '--');

/** @param candles [{ts,o,h,l,c,v}] oldest first, needs ~60+ bars
 *  @param opts {intraday, swingK, minAdx, callScore, disable:[id], callRule:'checklist'|'all'|'score', pcr: number|null (live option-chain PCR)} */
export function evaluate(candles, opts = {}) {
  const n = candles.length;
  if (n < 60) return { ok: false, reason: `Need at least 60 candles (have ${n})`, votes: [], call: 'WAIT', confidence: 0, score: 0, maxScore: 0 };
  const intraday = opts.intraday !== false, k = opts.swingK || 3;
  const i = n - 1, c = candles[i], price = c.c;
  const closes = candles.map(x => x.c);
  const rsi = Indicators.rsi(closes, 14)[i];
  const atr = Indicators.atr(candles, 14)[i] || (c.h - c.l) || 1;
  const adx = Indicators.adx(candles, 14)[i];

  const votes = [];
  const off = new Set(opts.disable || []);
  const add = (id, vote, reason) => {
    if (off.has(id)) return;
    const s = STRATEGIES.find(x => x.id === id);
    votes.push({ id, name: s.name, weight: s.weight, vote, reason });
  };

  // 1. EMA 9 + VWAP (intraday: VWAP resets each session; on daily+ candles only the EMA side is meaningful, so it stays neutral)
  if (intraday) { const e = emaVwapSignal(candles, i); add('emavwap', e.vote, e.reason); }         // left out on daily+ candles (VWAP is intraday)

  // 2. RSI momentum (no chasing extremes)
  if (rsi >= 75) add('rsi', 0, `RSI ${rsi.toFixed(0)} is overbought, not chasing`);
  else if (rsi > 55) add('rsi', 1, `RSI ${rsi.toFixed(0)} shows bullish momentum`);
  else if (rsi <= 25) add('rsi', 0, `RSI ${rsi.toFixed(0)} is oversold, not chasing`);
  else if (rsi < 45) add('rsi', -1, `RSI ${rsi.toFixed(0)} shows bearish momentum`);
  else add('rsi', 0, `RSI ${rsi.toFixed(0)} is neutral`);

  // 3. support / resistance, 4. previous day OHLC: both need an earlier session in the data (intraday only)
  let srRead = null, po = null;
  if (intraday) {                                  // left out on daily+ candles: previous-session levels are an intraday measure
    srRead = srSignal(candles, i, k); add('sr', srRead.vote, srRead.reason);
    po = pohlcSignal(candles, i); add('pohlc', po.vote, po.reason);
  }

  // 5. trend line, 6. chart pattern
  const tl = trendlineSignal(candles, i, k); add('trendline', tl.vote, tl.reason);
  const pt = patternSignal(candles, i, k); add('pattern', pt.vote, pt.reason);

  // 7. put-call ratio from the live option chain (no history exists, so backtests and symbols without a chain leave it out)
  if (Number.isFinite(opts.pcr) && opts.pcr > 0) { const p = pcrVote(opts.pcr); add('pcr', p.vote, p.reason); }

  const score = votes.reduce((a, v) => a + v.vote * v.weight, 0);
  const maxScore = votes.reduce((a, v) => a + v.weight, 0);
  const minAdx = opts.minAdx ?? MIN_ADX, callScore = opts.callScore ?? CALL_SCORE, rule = opts.callRule || 'checklist';
  let call = 'WAIT', why = '', agreeing = 0;
  if (maxScore <= 0) why = 'No strategy is switched on';
  else if (adx < minAdx) why = `ADX ${adx.toFixed(0)} is below ${minAdx}: range-bound, no call`;
  else if (rule === 'checklist') {
    const r = checklist(votes);
    if (r.dir) { call = r.dir > 0 ? 'BUY CE' : 'BUY PE'; agreeing = r.agree; } else why = r.why;
  } else if (rule === 'all') {
    const voters = votes.map(v => v.vote);
    if (voters.every(x => x === 1)) call = 'BUY CE';
    else if (voters.every(x => x === -1)) call = 'BUY PE';
    else why = `Not every switched-on part agrees (${voters.filter(x => x === 1).length} up, ${voters.filter(x => x === -1).length} down, ${voters.filter(x => x === 0).length} neutral)`;
    agreeing = votes.length;
  } else if (score >= callScore) { call = 'BUY CE'; agreeing = votes.filter(v => v.vote === 1).length; }
  else if (score <= -callScore) { call = 'BUY PE'; agreeing = votes.filter(v => v.vote === -1).length; }
  else why = `Votes are mixed (score ${score > 0 ? '+' : ''}${score} of ±${maxScore})`;
  const confidence = maxScore <= 0 ? 0 : call === 'WAIT' ? Math.round(30 + 20 * Math.abs(score) / maxScore) : Math.min(95, Math.round(50 + 45 * agreeing / votes.length));

  const dir = call === 'BUY CE' ? 1 : call === 'BUY PE' ? -1 : (score >= 0 ? 1 : -1);
  const levels = { entry: price, sl: price - dir * 1.5 * atr, t1: price + dir * 2 * atr, t2: price + dir * 3.5 * atr, atr };
  return { ok: true, call, confidence, score, maxScore, adx, rsi, price, atr, votes, levels, sr: srRead, pohlc: po, trendline: tl, pattern: pt, reason: why, ts: c.ts };
}

/** The checklist rule over the switched-on votes: {dir: +1|-1|0, agree, why}. */
export function checklist(votes) {
  const core = votes.filter(v => CORE_IDS.includes(v.id)), oth = votes.filter(v => !CORE_IDS.includes(v.id));
  let d = 0;
  if (core.length) {
    if (core.every(v => v.vote === 1)) d = 1;
    else if (core.every(v => v.vote === -1)) d = -1;
    else return { dir: 0, agree: 0, why: `${core.map(v => v.name).join(' and ')} do not point the same way` };
  } else {
    const s = oth.reduce((a, v) => a + v.vote, 0);
    d = s > 0 ? 1 : s < 0 ? -1 : 0;
    if (!d) return { dir: 0, agree: 0, why: 'The parts do not lean either way' };
  }
  const need = Math.min(CHECKLIST_MIN, oth.length);
  const agree = oth.filter(v => v.vote === d).length, against = oth.filter(v => v.vote === -d);
  if (against.length) return { dir: 0, agree: 0, why: `${against.map(v => v.name).join(', ')} point${against.length === 1 ? 's' : ''} the other way` };
  if (agree < need) return { dir: 0, agree: 0, why: `Only ${agree} of ${oth.length} confirming parts agree (need ${need})` };
  return { dir: d, agree: core.length + agree, why: '' };
}

/** Primary timeframe decides; the faster timeframe must not disagree. */
export function combine(primary, confirm) {
  if (!primary?.ok) return { ...(primary || {}), call: 'WAIT', confidence: 0, note: primary?.reason || 'No data' };
  const out = { ...primary, note: primary.reason || '' };
  if (!confirm?.ok || primary.call === 'WAIT') return out;
  const opposite = (primary.call === 'BUY CE' && confirm.call === 'BUY PE') || (primary.call === 'BUY PE' && confirm.call === 'BUY CE');
  if (opposite) return { ...out, call: 'WAIT', confidence: 40, note: `${primary.call} on the slower chart is contradicted by ${confirm.call} on the faster chart` };
  if (confirm.call === primary.call) return { ...out, confidence: Math.min(97, primary.confidence + 5), note: 'Both timeframes agree' };
  return out;
}
