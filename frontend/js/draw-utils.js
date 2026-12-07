'use strict';
/* Pure geometry for the chart drawing tools (no DOM, so node tests can import it). A drawing is { id, type, a: {time, price}, b? }, with time in the
   chart's own seconds, so it stays on the same moment and price whatever the timeframe. */

/** Tools that need one click; the others need two. */
export const ONE_POINT = new Set(['hline', 'vline']);
export const FIB_LEVELS = [0, 0.236, 0.382, 0.5, 0.618, 0.786, 1];

/** The usual seconds between bars (the middle gap, so nights and weekends do not count). */
function step(times) {
  const gaps = times.slice(1).map((t, i) => t - times[i]).sort((a, b) => a - b);
  return gaps.length ? gaps[gaps.length >> 1] : 300;
}

/** Where `time` sits on the bar axis: the bar's index, a fraction between two bars, or beyond either end at the usual bar spacing. */
export function timeToLogical(times, time) {
  const n = times.length;
  if (!n) return null;
  if (time <= times[0]) return (time - times[0]) / step(times);
  if (time >= times[n - 1]) return n - 1 + (time - times[n - 1]) / step(times);
  let lo = 0, hi = n - 1;
  while (hi - lo > 1) { const mid = (lo + hi) >> 1; if (times[mid] <= time) lo = mid; else hi = mid; }
  return lo + (time - times[lo]) / (times[hi] - times[lo]);
}

/** The reverse: the time at a bar position. */
export function logicalToTime(times, logical) {
  const n = times.length;
  if (!n) return null;
  if (logical <= 0) return Math.round(times[0] + logical * step(times));
  if (logical >= n - 1) return Math.round(times[n - 1] + (logical - (n - 1)) * step(times));
  const i = Math.floor(logical);
  return Math.round(times[i] + (logical - i) * (times[i + 1] - times[i]));
}

function toSegment(p, a, b, ray = false) {
  const dx = b.x - a.x, dy = b.y - a.y, len = dx * dx + dy * dy;
  let k = len ? ((p.x - a.x) * dx + (p.y - a.y) * dy) / len : 0;
  k = Math.max(0, ray ? k : Math.min(1, k));
  return Math.hypot(p.x - (a.x + k * dx), p.y - (a.y + k * dy));
}

/** Pixels from point p to a drawing whose ends are already in pixels (a, b). */
export function distanceTo(type, p, a, b) {
  if (type === 'hline') return Math.abs(p.y - a.y);
  if (type === 'vline') return Math.abs(p.x - a.x);
  if (type === 'trend' || type === 'ray') return toSegment(p, a, b, type === 'ray');
  const corners = [{ x: a.x, y: a.y }, { x: b.x, y: a.y }, { x: b.x, y: b.y }, { x: a.x, y: b.y }];
  if (type === 'rect') return Math.min(...corners.map((c, i) => toSegment(p, c, corners[(i + 1) % 4])));
  return Math.min(...FIB_LEVELS.map(f => {                        // fib: its level lines
    const y = b.y + (a.y - b.y) * f;
    return toSegment(p, { x: a.x, y }, { x: b.x, y });
  }));
}

/** The drawing moved by `bars` along the axis and `dPrice` in price. */
export function moved(shape, times, bars, dPrice) {
  const shift = pt => pt && { time: logicalToTime(times, timeToLogical(times, pt.time) + bars), price: +(pt.price + dPrice).toFixed(2) };
  return { ...shape, a: shift(shape.a), ...(shape.b ? { b: shift(shape.b) } : {}) };
}
