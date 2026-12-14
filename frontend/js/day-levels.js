'use strict';
/* The day's pivot lines (S2, S1, P, R1, R2, the same numbers as the pre-market message) and the strategy signals, for the Dashboard and Option chain charts.
   The lines are for one day only: each draw removes the ones before, so yesterday's never stay. Lines you draw yourself (draw-tools.js) are not touched.
   Data from GET /api/cpr/history ({today: {date, P, R1, S1, R2, S2}, trades: [{strategy, signal_t, dir, ...}]}). Pure functions first (tested). */
import { candleAt } from './trade-marks.js';

const IST_SHIFT = 19800;
const GREEN = '#4ade80', RED = '#f87171', AMBER = '#fbbf24';

/** [{price, title, color}] of the lines to draw. show: {pivot, levels}. */
export function dayLevelLines(levels, show = { pivot: true, levels: true }) {
  if (!levels) return [];
  return [['R2', GREEN, show.levels], ['R1', GREEN, show.levels], ['P', AMBER, show.pivot], ['S1', RED, show.levels], ['S2', RED, show.levels]]
    .filter(([k, , on]) => on && Number.isFinite(levels[k]))
    .map(([k, color]) => ({ price: levels[k], title: k, color }));
}

/** The same lines for a past day, from the chart's per-day levels (bar replay). */
export function levelsOfDay(L) {
  if (!L) return null;
  const range = L.pdh - L.pdl;
  return { P: L.pivot, R1: L.r1, S1: L.s1, R2: L.pivot + range, S2: L.pivot - range };
}

/** The 9 and 21 EMA of the candles' closes (as backend/ema_cross.py computes them). */
export function emaLines(candles) {
  const line = n => candles.reduce((out, c) => { out.push(out.length ? out[out.length - 1] + (2 / (n + 1)) * (c.c - out[out.length - 1]) : c.c); return out; }, []);
  return { fast: line(9), slow: line(21) };
}

/** The server's 9 EMA / 20 VWMA ({tf, points: [{t, fast, slow}]}; an index needs its future's volume, so they are not computed here) on the chart's own candles.
    Empty when the chart's timeframe is not the strategy's. */
export function vwmaOnCandles(lines, candles) {
  if (!lines?.points?.length || candles.length < 2) return [];
  const step = Math.min(...candles.slice(1, 60).map((c, i) => c.ts - candles[i].ts));
  if (step !== lines.tf * 60000) return [];
  const at = new Map(lines.points.map(p => [p.t * 1000, p]));
  return candles.filter(c => at.has(c.ts)).map(c => ({ time: c.ts / 1000 + IST_SHIFT, fast: at.get(c.ts).fast, slow: at.get(c.ts).slow }));
}

/** An arrow at each signal's candle. dir: 1 = CE signals only, -1 = PE only, 0 = both. */
export function signalMarks(trades, candles, dir = 0) {
  if (!Array.isArray(trades) || !candles.length) return [];
  const groups = new Map();                              // one mark per candle and side, however many strategies signalled there
  for (const t of trades) {
    if (dir && t.dir !== dir) continue;
    const a = candleAt(candles, t.signal_t * 1000);
    if (a < 0) continue;
    const key = `${a}:${t.dir > 0}`;
    if (!groups.has(key)) groups.set(key, { a, ce: t.dir > 0, names: [] });
    const name = shortName(t.strategy);
    if (!groups.get(key).names.includes(name)) groups.get(key).names.push(name);
  }
  const out = [...groups.values()].map(({ a, ce, names }) => {
    // on an option's own chart the signal means "buy this", so the arrow points up under the candle
    const up = dir ? true : ce;
    const shown = names.length > 3 ? `${names.slice(0, 3).join('+')}+${names.length - 3} more` : names.join('+');
    return { time: candles[a].ts / 1000 + IST_SHIFT, position: up ? 'belowBar' : 'aboveBar', shape: up ? 'arrowUp' : 'arrowDown', color: ce ? '#3ddc97' : '#ff6b6b', size: 2,
      text: `${shown} ${ce ? 'CE' : 'PE'}` };
  });
  return out.sort((x, y) => x.time - y.time);
}

/** A strategy's name on a mark: the sheet's numbered ones as S1 to S12, others cut to fit. */
export function shortName(strategy) {
  const name = String(strategy || 'CPR'), n = name.match(/^(\d+)\./);
  return n ? `S${n[1]}` : name.length > 14 ? `${name.slice(0, 13)}…` : name;
}

/** The price lines on one candle series. */
export function createLevelLines(series) {
  let made = [];
  const clear = () => { for (const l of made) series.removePriceLine(l); made = []; };
  return {
    clear,
    draw(levels, show) {
      clear();
      made = dayLevelLines(levels, show).map(x => series.createPriceLine({ price: x.price, color: x.color, lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title: x.title }));
    },
  };
}
