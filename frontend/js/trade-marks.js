'use strict';
/* Entry, exit and stop-loss marks for the paper trades (auto and manual) on a chart (lightweight-charts), from GET /api/paper/trades.
   On the chart of the traded thing itself (an option contract, or a stock bought as a stock) a trade draws its entry and exit, and lines for the entry, the stop
   and the target from the entry to the exit (to now while open). On the chart of the underlying (the index / stock an option is on) the option's prices cannot
   be lines on that axis, so the trade is marked at its entry and exit candles and the words carry the prices. Pure functions first (tested), then the layer. */

const IST_SHIFT = 19800;       // lightweight-charts draws UTC; shift so the axis reads IST
const NO_STOP = 0.05;          // the stop the app stores when a position's exit follows something else (backend: strategy_live.NO_STOP)
const SOURCE = { auto: 'AUTO', cpr: 'CPR', strat: 'STRAT', delivery: 'DELIVERY' };

/** "NIFTY 50" / "Nifty" / "^NSEI" -> NIFTY, "RELIANCE.NS" -> RELIANCE: the underlying's name as the backend keeps it. */
export function underlyingOf(sym) {
  const s = String(sym || '').toUpperCase().replace(/\.NS$/, '').trim();
  if (['NIFTY 50', 'NIFTY', '^NSEI'].includes(s)) return 'NIFTY';
  if (['BANK NIFTY', 'BANKNIFTY', '^NSEBANK'].includes(s)) return 'BANKNIFTY';
  if (['SENSEX', '^BSESN'].includes(s)) return 'SENSEX';
  return s.replace(/\s+/g, '');
}

/** The stop and target of a trade that mean something on its own chart: not the 0.05 placeholder stop, not the 50x-entry placeholder target. */
export const realStop = t => (t.sl != null && t.sl > NO_STOP ? t.sl : null);
export const realTarget = t => (t.tp != null && t.entry > 0 && t.tp < t.entry * 49 ? t.tp : null);

const n2 = v => Number(v).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const rupees = v => `${v >= 0 ? '+' : '-'}₹${Math.abs(Math.round(v)).toLocaleString('en-IN')}`;
const why = r => (/sl|stop/i.test(r || '') ? 'SL' : /target|tp/i.test(r || '') ? 'TP' : /square|15:15/i.test(r || '') ? 'Square-off' : 'Exit');

/** Index of the last candle starting at or before ts (ms) and less than a day before it, else -1. */
export function candleAt(candles, ts) {
  let lo = 0, hi = candles.length - 1, r = -1;
  while (lo <= hi) { const mid = (lo + hi) >> 1; if (candles[mid].ts <= ts) { r = mid; lo = mid + 1; } else hi = mid - 1; }
  return r >= 0 && ts - candles[r].ts < 24 * 3600e3 ? r : -1;
}

/**
 * What to draw on a chart of `sym` over `candles` ([{ts (ms)}]): { markers: [{time, position, shape, color, text, size}], segments: [{key, color, style, title, from, to, value}] }.
 * `own` trades are those of this very symbol (lines and exact prices); `under` are options on it (marks only).
 */
export function tradeMarks(trades, sym, candles) {
  const out = { markers: [], segments: [] };
  if (!candles.length || !Array.isArray(trades)) return out;
  const me = String(sym || '').toUpperCase().replace(/\.NS$/, '').replace(/\s+/g, ' ').trim(), und = underlyingOf(sym);
  const last = candles.length - 1;
  const time = i => candles[i].ts / 1000 + IST_SHIFT;
  for (const t of trades) {
    if (!t.entry_t && !t.exit_t) continue;
    const own = String(t.symbol).toUpperCase().replace(/\s+/g, ' ') === me || (!t.side && t.und === und);
    const under = !own && t.side && t.und === und;
    if (!own && !under) continue;
    const a = t.entry_t ? candleAt(candles, t.entry_t * 1000) : -1;
    const b = t.exit_t ? candleAt(candles, t.exit_t * 1000) : t.open ? last : -1;
    const long = t.type !== 'SHORT';
    const tag = SOURCE[t.source] ? `${SOURCE[t.source]} ` : '';
    const kind = under ? `${t.side} ${t.strike} ` : '';
    // an option trade is always bought, so on the underlying a CE is a bet up and a PE a bet down; on its own chart the entry sits under the bar
    const up = under ? t.side === 'CE' : long;
    if (a >= 0) {
      const stop = realStop(t);
      out.markers.push({ time: time(a), position: up ? 'belowBar' : 'aboveBar', shape: 'square', color: '#60a5fa', size: 1,
        text: `${tag}${under ? `${kind}in ${n2(t.entry)}${stop != null ? ` · SL ${n2(stop)}` : ''}` : `Entry ${n2(t.entry)}`}` });
    }
    if (!t.open && b >= 0 && t.exit != null) {
      const win = (t.pnl ?? 0) >= 0;
      out.markers.push({ time: time(b), position: up ? 'aboveBar' : 'belowBar', shape: 'square', color: win ? '#3ddc97' : '#ff6b6b', size: 1,
        text: `${tag}${under ? `${kind}out ${n2(t.exit)}` : `${why(t.reason)} ${n2(t.exit)}`}${t.pnl != null ? ` ${rupees(t.pnl)}` : ''}` });
    }
    if (own && a >= 0 && b >= a) {
      const key = `${t.symbol}|${t.entry_t}`, title = t.open;
      const line = (name, value, color, style, label) => value != null && out.segments.push({ key: `${key}|${name}`, color, style, title: title ? label : '', from: time(a), to: time(b), value });
      line('entry', t.entry, '#60a5fa', 1, 'Entry');
      line('stop', realStop(t), '#ff6b6b', 2, 'SL');
      line('target', realTarget(t), '#3ddc97', 2, 'Target');
    }
  }
  out.markers.sort((x, y) => x.time - y.time);
  return out;
}

/** Merge two marker lists in time order (lightweight-charts wants them sorted). */
export const mergeMarkers = (...lists) => lists.flat().sort((x, y) => x.time - y.time);

/** The lines of a chart's trades: a pool of line series that is reused, so redrawing every few seconds creates nothing new. */
export function createTradeLayer(chart) {
  const pool = [];
  const series = i => pool[i] ||= chart.addLineSeries({ priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false, lineWidth: 1 });
  return {
    draw(segments) {
      segments.forEach((s, i) => {
        const l = series(i);
        l.applyOptions({ color: s.color, lineStyle: s.style, title: s.title || '', lastValueVisible: !!s.title });
        l.setData(s.from === s.to ? [{ time: s.from, value: s.value }] : [{ time: s.from, value: s.value }, { time: s.to, value: s.value }]);
      });
      for (let i = segments.length; i < pool.length; i++) pool[i].setData([]);
    },
    clear() { this.draw([]); },
  };
}
