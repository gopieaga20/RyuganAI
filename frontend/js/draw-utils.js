'use strict';
/* Pure geometry for the chart drawing tools (no DOM, so node tests can import it). A drawing is { id, type, a: {time, price}, b?, c? }, with time in the
   chart's own seconds, so it stays on the same moment and price whatever the timeframe. */

/** Tools that need one click, and those that need three; the others need two. */
export const ONE_POINT = new Set(['hline', 'vline']);
export const clicksFor = type => ONE_POINT.has(type) ? 1 : type === 'fibext' ? 3 : 2;
/** Trend-based Fib extension: the move a -> b laid off from c (where the pullback ended), at these multiples (TradingView's). */
export const EXT_LEVELS = [0, 0.5, 0.618, 1, 1.272, 1.618, 2];
/** Where its level lines start and end (pixels): from the leftmost of a and c to the rightmost point, at least 150 wide. */
export function extSpan(a, b, c) {
  const x1 = Math.min(a.x, c.x);
  return [x1, Math.max(b.x, c.x, x1 + 150)];
}
export const FIB_LEVELS = [0, 0.236, 0.382, 0.5, 0.618, 0.786, 1];

/** The usual seconds between bars (the middle gap, so nights and weekends do not count). */
function step(times) {
  const gaps = times.slice(1).map((t, i) => t - times[i]).sort((a, b) => a - b);
  return gaps.length ? gaps[gaps.length >> 1] : 300;
}

const DAY = 86400, OPEN = 9 * 3600 + 15 * 60, CLOSE = 15 * 3600 + 30 * 60, SESSION = CLOSE - OPEN;
const weekday = t => (Math.floor(t / DAY) + 3) % 7;                      // 0 = Monday (chart times are India time)
const inSession = t => weekday(t) < 5 && t % DAY >= OPEN && t % DAY <= CLOSE;
/** Market time (Mon-Fri 09:15-15:30, holidays unknown) from the epoch to `t`, in seconds; and the time at such a count. */
const marketTime = t => (Math.floor((Math.floor(t / DAY) + 3) / 7) * 5 + Math.min(weekday(t), 5)) * SESSION
  + (weekday(t) < 5 ? Math.min(CLOSE, Math.max(OPEN, t % DAY)) - OPEN : 0);
function atMarketTime(m) {
  const sessions = Math.floor(m / SESSION), day = Math.floor(sessions / 5) * 7 + (sessions - Math.floor(sessions / 5) * 5) - 3;
  return day * DAY + OPEN + (m - sessions * SESSION);
}
/** Beyond the loaded bars of an intraday chart of the market's hours, nights and weekends hold no bars, so only market time is counted there. */
const marketOnly = times => step(times) < DAY && inSession(times[0]) && inSession(times[times.length - 1]);
const gap = (times, from, to) => (marketOnly(times) ? marketTime(to) - marketTime(from) : to - from) / step(times);
const after = (times, from, bars) => Math.round(marketOnly(times) ? atMarketTime(marketTime(from) + bars * step(times)) : from + bars * step(times));

/** Where `time` sits on the bar axis: the bar's index, a fraction between two bars, or beyond either end at the usual bar spacing. */
export function timeToLogical(times, time) {
  const n = times.length;
  if (!n) return null;
  if (time <= times[0]) return gap(times, times[0], time);
  if (time >= times[n - 1]) return n - 1 + gap(times, times[n - 1], time);
  let lo = 0, hi = n - 1;
  while (hi - lo > 1) { const mid = (lo + hi) >> 1; if (times[mid] <= time) lo = mid; else hi = mid; }
  return lo + (time - times[lo]) / (times[hi] - times[lo]);
}

/** The reverse: the time at a bar position. */
export function logicalToTime(times, logical) {
  const n = times.length;
  if (!n) return null;
  if (logical <= 0) return after(times, times[0], logical);
  if (logical >= n - 1) return after(times, times[n - 1], logical - (n - 1));
  const i = Math.floor(logical);
  return Math.round(times[i] + (logical - i) * (times[i + 1] - times[i]));
}

/** The bar that contains `time`, so a point marked on a 1-minute candle sits on the 5-minute, hourly or daily candle holding that minute. A time earlier in a
 *  date than that date's first bar (a daily chart's stamp seen on an intraday one) takes that first bar. Outside the loaded bars: the slot it would fall in. */
export function barOf(times, time) {
  const logical = timeToLogical(times, time);
  if (logical == null) return null;
  const i = Math.floor(logical + 1e-9), next = times[i + 1], date = t => Math.floor(t / DAY);
  return next != null && time % DAY < OPEN && date(next) === date(time) && date(times[i] ?? -DAY) !== date(time) ? i + 1 : i;
}

/** Bar positions of a drawing's two ends. Both in one candle keep their places inside it, or a slanted line would turn upright. */
export function endsOf(times, a, b) {
  const la = barOf(times, a.time), lb = b ? barOf(times, b.time) : null;
  return b && la === lb && a.time !== b.time ? [timeToLogical(times, a.time), timeToLogical(times, b.time)] : [la, lb];
}

/** Pixels of a bar position. The chart library places whole bars only (a fraction comes back as 0), so a fraction is worked out between its two bars. */
export function coordinateAt(logical, wholeBar) {
  const i = Math.floor(logical), x = wholeBar(i);
  if (x == null || i === logical) return x;
  const next = wholeBar(i + 1);
  return next == null ? null : x + (next - x) * (logical - i);
}

function toSegment(p, a, b, ray = false) {
  const dx = b.x - a.x, dy = b.y - a.y, len = dx * dx + dy * dy;
  let k = len ? ((p.x - a.x) * dx + (p.y - a.y) * dy) / len : 0;
  k = Math.max(0, ray ? k : Math.min(1, k));
  return Math.hypot(p.x - (a.x + k * dx), p.y - (a.y + k * dy));
}

/** Pixels from point p to a drawing whose ends are already in pixels (a, b). */
export function distanceTo(type, p, a, b, c) {
  if (type === 'fibext') {                                        // its level lines and the two anchor lines
    const [x1, x2] = extSpan(a, b, c);
    return Math.min(toSegment(p, a, b), toSegment(p, b, c), ...EXT_LEVELS.map(f => { const y = c.y + (b.y - a.y) * f; return toSegment(p, { x: x1, y }, { x: x2, y }); }));
  }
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
  return { ...shape, a: shift(shape.a), ...(shape.b ? { b: shift(shape.b) } : {}), ...(shape.c ? { c: shift(shape.c) } : {}) };
}
