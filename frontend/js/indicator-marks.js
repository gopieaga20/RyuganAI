'use strict';
/* Chart marks for indicator signals on any symbol, worked out from the chart's own candles (no server, so every stock gets them):
   the EMA 9 / 21 crossing, the close crossing the VWAP (intraday charts) and the close crossing the CPR top / bottom (when the day's levels are known).
   A mark is a small dot, so it does not hide the strategy arrows. These are the indicators' own crossings, not trade signals. */

const IST_SHIFT = 19800;
const UP = '#3ddc97', DOWN = '#ff6b6b';
export const WARMUP = 21;                       // the slow EMA needs about this many candles before a crossing means anything

const sign = x => (x > 0 ? 1 : x < 0 ? -1 : 0);

/** Marks for the candles `cs`.
 *  fast, slow: the EMA 9 / 21 per candle; vwap: the VWAP per candle (null to leave it out);
 *  cpr: (candle) => {top, bottom} of that candle's session, or null (null to leave the CPR out); day: (candle) => session key. */
export function indicatorMarks(cs, { fast = null, slow = null, vwap = null, cpr = null, day = () => 0 } = {}) {
  const out = [];
  const add = (i, up, text) => out.push({ time: cs[i].ts / 1000 + IST_SHIFT, position: up ? 'belowBar' : 'aboveBar', shape: 'circle', color: up ? UP : DOWN, text, size: 1 });
  for (let i = 1; i < cs.length; i++) {
    const c = cs[i], p = cs[i - 1];
    if (fast && slow && i >= WARMUP) {
      const was = sign(fast[i - 1] - slow[i - 1]), now = sign(fast[i] - slow[i]);
      if (now && was && now !== was) add(i, now > 0, now > 0 ? 'EMA ↑' : 'EMA ↓');
    }
    if (day(c) !== day(p)) continue;                                   // a new session: nothing to cross yet
    if (vwap && Number.isFinite(vwap[i]) && Number.isFinite(vwap[i - 1])) {
      if (p.c <= vwap[i - 1] && c.c > vwap[i]) add(i, true, 'VWAP ↑');
      else if (p.c >= vwap[i - 1] && c.c < vwap[i]) add(i, false, 'VWAP ↓');
    }
    const L = cpr && cpr(c);
    if (L && Number.isFinite(L.top) && Number.isFinite(L.bottom)) {
      if (p.c <= L.top && c.c > L.top) add(i, true, 'CPR ↑');
      else if (p.c >= L.bottom && c.c < L.bottom) add(i, false, 'CPR ↓');
    }
  }
  return out;
}
