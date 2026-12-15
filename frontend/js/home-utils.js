'use strict';
/* Pure helpers of the Dashboard cards (tested). */

/** SVG points of the day's closes in a w × h box, plus the y of yesterday's close. The box always includes that close. */
export function sparkPoints(line, prevClose, w = 100, h = 36, pad = 2) {
  const values = (line || []).filter(Number.isFinite);
  if (values.length < 2) return { points: '', base: null };
  const all = Number.isFinite(prevClose) ? [...values, prevClose] : values;
  const min = Math.min(...all), span = Math.max(...all) - min || 1;
  const y = v => +(pad + (h - 2 * pad) * (1 - (v - min) / span)).toFixed(2);
  const points = values.map((v, i) => `${+((i / (values.length - 1)) * w).toFixed(2)},${y(v)}`).join(' ');
  return { points, base: Number.isFinite(prevClose) ? y(prevClose) : null };
}

/** The cards to show: those matching the search, in the picked order. */
export function arrange(stocks, search = '', sort = 'name') {
  const q = search.trim().toLowerCase();
  const found = (stocks || []).filter(s => !q || s.symbol.toLowerCase().includes(q) || s.name.toLowerCase().includes(q));
  const by = { up: (a, b) => b.change_pct - a.change_pct, down: (a, b) => a.change_pct - b.change_pct, name: (a, b) => a.name.localeCompare(b.name) };
  return found.sort(by[sort] || by.name);
}

export const tone = change => (change >= 0 ? 'up' : 'down');
