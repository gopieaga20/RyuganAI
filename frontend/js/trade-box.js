'use strict';
/* S8's latest trade as a box on a lightweight-charts price chart: red from the entry to the stop, green from the entry to the farthest target, a line at each
   level and a tag with its price on the right. The levels come from the server with the trade ("plan", backend/cpr_backtest.ce_day). Pure functions first
   (tested), then the layer. */
import { candleAt } from './trade-marks.js';

const IST_SHIFT = 19800, TAG_H = 20, GAP = 3;
const look = width => (width < 480 ? { font: '600 10px sans-serif', ahead: 2, tag: 92, short: true } : { font: '600 11px sans-serif', ahead: 8, tag: 150, short: false });      // ahead: candle widths between the last candle and the tags
const RED = '239,83,80', GREEN = '38,166,154', BLUE = '33,150,243';
const fmt = v => Number(v).toFixed(2);

/** The trade to draw: the latest one with a plan that began on the last shown candle's day. null = none. `trades`: seconds; `candles`: [{ts (ms)}]. */
export function pickTrade(trades, candles) {
  if (!Array.isArray(trades) || !candles.length) return null;
  const last = candles[candles.length - 1].ts, day = ms => Math.floor((ms / 1000 + IST_SHIFT) / 86400);
  const open = trades.filter(t => t.plan && t.entry_t * 1000 <= last && day(t.entry_t * 1000) === day(last));
  return open.length ? open.reduce((a, b) => (b.entry_t >= a.entry_t ? b : a)) : null;
}

/** {from, to (candle indexes), closed, rows: [{kind, text, price, rgb, faint}]} of one trade, as known at the last shown candle (bar replay). */
export function boxOf(trade, candles) {
  if (!trade?.plan || trade.stop == null || !candles.length) return null;      // no stop on this price: an option trade with its own levels
  const last = candles[candles.length - 1].ts, from = candleAt(candles, trade.entry_t * 1000);
  if (from < 0) return null;
  const closed = trade.why !== 'end of data' && trade.exit_t * 1000 <= last;
  const to = closed ? candleAt(candles, trade.exit_t * 1000) : candles.length - 1;
  const booked = (trade.parts || []).filter(p => p.t * 1000 <= last).length;
  let n = 0;
  const rows = trade.plan.map(l => {
    const done = l.book && (n++ < booked || (closed && trade.why === 'Target'));
    return { kind: 'tp', text: `${done ? '✓' : '◆'} ${l.name} ${fmt(l.price)}${l.book ? '' : ' (guide)'}`, price: l.price, rgb: GREEN, faint: !l.book };
  });
  rows.push({ kind: 'entry', text: `▶ Entry ${fmt(trade.entry)}`, price: trade.entry, rgb: BLUE, faint: false },
    { kind: 'sl', text: `✕ SL ${fmt(trade.stop)}`, price: trade.stop, rgb: RED, faint: false });
  return { from, to: to < 0 ? from : to, closed, rows };
}

/** Move tags apart so none covers another: the centres, in the order given, each at least `h` from the next. */
export function spread(ys, h) {
  const order = ys.map((y, i) => ({ y, i })).sort((a, b) => a.y - b.y), out = [];
  let groups = [];
  for (const o of order) {                                             // tags that touch form a group, centred on where they belong
    groups.push({ sum: o.y, items: [o] });
    for (let g = groups.length - 1; g > 0; g--) {
      const a = groups[g - 1], b = groups[g], mid = x => x.sum / x.items.length, half = x => x.items.length * h / 2;
      if (mid(a) + half(a) <= mid(b) - half(b)) break;
      groups.splice(g - 1, 2, { sum: a.sum + b.sum, items: [...a.items, ...b.items] });
    }
  }
  for (const g of groups) g.items.forEach((o, k) => { out[o.i] = g.sum / g.items.length + (k - (g.items.length - 1) / 2) * h; });
  return out;
}

/** Candle widths to leave free on the right of `bars` candles, in a pane this wide, so the tags cover none of them. */
export function roomFor(width, bars) {
  const { ahead, tag } = look(width), each = Math.max(1, (width - tag) / (bars + ahead));
  return Math.ceil(ahead + tag / each);
}

export function createTradeBox(chart, series) {
  let box = null, times = [], redraw = () => {};
  const inView = fn => ({ draw: target => target.useMediaCoordinateSpace(({ context: g, mediaSize }) => {
    if (!box) return;
    const scale = chart.timeScale(), bar = scale.options().barSpacing || 6;
    const x1 = scale.timeToCoordinate(times[0]), xEnd = scale.timeToCoordinate(times[1]), xLast = scale.timeToCoordinate(times[2]);
    if (x1 == null || xEnd == null || xLast == null) return;
    const y = p => series.priceToCoordinate(p), left = x1 - bar / 2, l = look(mediaSize.width), tags = xLast + bar * l.ahead;
    if (left > mediaSize.width || tags < 0 || box.rows.some(r => y(r.price) == null)) return;
    g.save();
    g.font = l.font;
    const words = box.rows.map(r => (l.short ? r.text.replace(/^[◆▶✕] | \(guide\)$/g, '') : r.text)), wide = Math.max(...words.map(w => g.measureText(w).width)) + 14;
    fn(g, { words, y, left, end: box.closed ? xEnd + bar / 2 : tags, right: Math.min(tags, mediaSize.width - wide - 8) });
    g.restore();
  }) });
  const back = inView((g, { y, left, end, right }) => {                // the shading, behind the candles
    const entry = y(box.rows.find(r => r.kind === 'entry').price), stop = y(box.rows.find(r => r.kind === 'sl').price);
    const tps = box.rows.filter(r => r.kind === 'tp').map(r => y(r.price)), far = tps.length ? tps.reduce((a, b) => (Math.abs(b - entry) > Math.abs(a - entry) ? b : a)) : entry;
    const w = Math.max(0, Math.min(end, right) - left);
    g.fillStyle = `rgba(${RED},.20)`; g.fillRect(left, Math.min(entry, stop), w, Math.abs(entry - stop));
    g.fillStyle = `rgba(${GREEN},.15)`; g.fillRect(left, Math.min(entry, far), w, Math.abs(entry - far));
  });
  const front = inView((g, { words, y, left, end, right }) => {               // the lines and tags, over the candles
    const ys = box.rows.map(r => y(r.price)), at = spread(ys, TAG_H + GAP);
    box.rows.forEach((r, i) => {
      const stop = Math.min(end, right), line = (a, b, alpha) => { g.strokeStyle = `rgba(${r.rgb},${alpha})`; g.beginPath(); g.moveTo(a, ys[i]); g.lineTo(b, ys[i]); g.stroke(); };
      g.lineWidth = r.kind === 'sl' ? 2 : 1;
      g.setLineDash(r.kind === 'sl' ? [] : [6, 5]);
      if (stop > left) line(left, stop, r.faint ? 0.5 : 1);
      if (stop < right) line(stop, right, 0.3);                        // after the exit: only a hint that leads to the tag
      g.setLineDash([]);
      const w = g.measureText(words[i]).width + 14, x = right + 7, top = at[i] - TAG_H / 2;
      g.globalAlpha = r.faint ? 0.65 : 1;
      g.fillStyle = `rgb(${r.rgb})`;
      g.beginPath(); g.moveTo(right, ys[i]); g.lineTo(x, at[i] - 6); g.lineTo(x, at[i] + 6); g.fill();
      g.fillRect(x, top, w, TAG_H);
      g.fillStyle = '#fff'; g.textBaseline = 'middle';
      g.fillText(words[i], x + 7, at[i] + 0.5);
      g.globalAlpha = 1;
    });
  });
  const views = [{ zOrder: () => 'bottom', renderer: () => back }, { zOrder: () => 'top', renderer: () => front }];
  series.attachPrimitive({ attached: p => { redraw = p.requestUpdate; }, detached: () => { redraw = () => {}; }, paneViews: () => views, updateAllViews: () => {},
    autoscaleInfo: (a, b) => {                                         // keep every level in the price scale while the box is in view
      if (!box || b < box.from || a > box.last + 8) return null;
      const p = box.rows.map(r => r.price);
      return { priceRange: { minValue: Math.min(...p), maxValue: Math.max(...p) } };
    } });
  return {
    /** candles: [{ts (ms)}], the ones on the chart. */
    set(trade, candles) {
      const b = trade ? boxOf(trade, candles) : null;
      box = b ? { ...b, last: candles.length - 1 } : null;
      times = b ? [b.from, b.to, candles.length - 1].map(i => candles[i].ts / 1000 + IST_SHIFT) : [];
      redraw();
    },
    clear() { box = null; redraw(); },
    get shown() { return !!box; },
  };
}
