'use strict';
/* Strategy boxes on a lightweight-charts price chart: the Fib levels (backend/fib_ext.zones) and, for the order block strategy (backend/liquidity.zones): each order block (solid edge) and fair value gap (dashed
   edge), green for a CE setup and red for a PE, from where it formed until the entry or the end of the setup; and a dot at each sweep. Pure functions first
   (tested), then the layer. */
import { candleAt } from './trade-marks.js';

const IST_SHIFT = 19800;
const rgb = dir => (dir > 0 ? '61,220,151' : '255,107,107');

/** [{from, to (chart times), top, bottom, label, rgb, dashed}] for the zones that fall on these candles ([{ts (ms)}]). */
export function zoneBoxes(zones, candles) {
  const out = [];
  if (!Array.isArray(zones) || !candles.length) return out;
  const last = candles[candles.length - 1].ts, time = i => candles[i].ts / 1000 + IST_SHIFT;
  for (const z of zones) {
    if (z.kind === 'sweep' || z.from * 1000 > last) continue;          // later than what is shown (bar replay)
    const a = candleAt(candles, z.from * 1000), b = candleAt(candles, Math.min(z.to * 1000, last));
    if (a < 0 || b < 0) continue;
    out.push({ from: time(a), to: time(b), top: z.top, bottom: z.bottom, label: z.label ?? (z.kind === 'ob' ? 'OB' : 'FVG'), rgb: rgb(z.dir), dashed: z.dashed ?? z.kind !== 'ob' });
  }
  return out;
}

/** A dot on each sweep candle: under it for a CE setup, over it for a PE. */
export function sweepMarks(zones, candles) {
  if (!Array.isArray(zones) || !candles.length) return [];
  const last = candles[candles.length - 1].ts;
  return zones.filter(z => z.kind === 'sweep' && z.t * 1000 <= last).map(z => ({ z, a: candleAt(candles, z.t * 1000) })).filter(x => x.a >= 0)
    .map(({ z, a }) => ({ time: candles[a].ts / 1000 + IST_SHIFT, position: z.dir > 0 ? 'belowBar' : 'aboveBar', shape: 'circle', color: `rgb(${rgb(z.dir)})`, size: 0.5 }))
    .sort((x, y) => x.time - y.time);
}

/** Draws the boxes behind the candles of one series. */
export function createZoneLayer(chart, series) {
  let boxes = [], redraw = () => {};
  function paint(g) {
    const scale = chart.timeScale(), half = (scale.options().barSpacing || 6) / 2;
    g.font = '10px sans-serif';
    for (const b of boxes) {
      const x1 = scale.timeToCoordinate(b.from), x2 = scale.timeToCoordinate(b.to);
      const y1 = series.priceToCoordinate(b.top), y2 = series.priceToCoordinate(b.bottom);
      if (x1 == null || x2 == null || y1 == null || y2 == null) continue;
      const x = x1 - half, w = x2 - x1 + 2 * half, h = Math.max(1, y2 - y1);
      g.fillStyle = `rgba(${b.rgb},${b.dashed ? 0.10 : 0.22})`;
      g.fillRect(x, y1, w, h);
      g.setLineDash(b.dashed ? [4, 3] : []);
      g.strokeStyle = `rgba(${b.rgb},.75)`;
      g.strokeRect(x, y1, w, h);
      g.fillStyle = `rgba(${b.rgb},.95)`;
      g.fillText(b.label, x + w + 3, y1 + Math.min(h, 10));
    }
    g.setLineDash([]);
  }
  const view = { zOrder: () => 'bottom', renderer: () => ({ draw: target => target.useMediaCoordinateSpace(({ context }) => { context.save(); paint(context); context.restore(); }) }) };
  series.attachPrimitive({ attached: p => { redraw = p.requestUpdate; }, detached: () => { redraw = () => {}; }, paneViews: () => [view], updateAllViews: () => {} });
  return {
    set(next) { boxes = next || []; redraw(); },
    clear() { boxes = []; redraw(); },
  };
}
