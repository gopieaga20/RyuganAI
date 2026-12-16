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
  const strength = s => s.signal?.agree ?? 0;
  const by = { score: (a, b) => strength(b) - strength(a) || Math.abs(b.change_pct) - Math.abs(a.change_pct), up: (a, b) => b.change_pct - a.change_pct, down: (a, b) => a.change_pct - b.change_pct, name: (a, b) => a.name.localeCompare(b.name) };
  return found.sort(by[sort] || by.name);
}

/** [bullish, bearish] of the cards: by their signal, else by the day's change. */
export function sides(cards) {
  const bull = c => (c.signal ? c.signal.bias === 'BULLISH' : c.change >= 0);
  return [cards.filter(bull), cards.filter(c => !bull(c))];
}

/** Today's candles as SVG, with the VWAP, the zone and those of the card's levels that are near enough to be drawn. */
export function candleSvg(sig, lines, w = 300, h = 90, pad = 9) {
  const bars = sig?.candles || [];
  if (bars.length < 2) return '';
  const hi = Math.max(...bars.map(b => b[1])), lo = Math.min(...bars.map(b => b[2])), reach = (hi - lo) || 1;
  const near = lines.filter(l => Number.isFinite(l.value) && l.value <= hi + reach / 2 && l.value >= lo - reach / 2);
  const top = Math.max(hi, ...near.map(l => l.value)), bottom = Math.min(lo, ...near.map(l => l.value)), span = (top - bottom) || 1;
  const y = v => +(pad + (h - 2 * pad) * (top - v) / span).toFixed(2);
  const step = w / Math.max(bars.length, 40), x = i => +((i + 0.5) * step).toFixed(2);
  const [z1, z2] = sig.zone || [];
  const zone = Number.isFinite(z1) ? `<rect class="sk-zone" x="0" width="${w}" y="${y(z2)}" height="${Math.max(1, +(y(z1) - y(z2)).toFixed(2))}"/>` : '';
  const candles = bars.map(([o, high, low, c], i) => `<g class="${c >= o ? 'u' : 'd'}"><line x1="${x(i)}" x2="${x(i)}" y1="${y(high)}" y2="${y(low)}"/>` +
    `<rect x="${+(x(i) - step * 0.33).toFixed(2)}" width="${+(step * 0.66).toFixed(2)}" y="${y(Math.max(o, c))}" height="${Math.max(0.8, +Math.abs(y(o) - y(c)).toFixed(2))}"/></g>`).join('');
  const vwap = (sig.vwap || []).map((v, i) => `${x(i)},${y(v)}`).join(' ');
  const levels = near.map(l => `<line class="sk-lv ${l.cls}" x1="0" x2="${w}" y1="${y(l.value)}" y2="${y(l.value)}"/><text class="sk-lt ${l.cls}" x="${w - 2}" y="${y(l.value) - 2}">${l.name}</text>`).join('');
  return `<svg class="sk-chart" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" aria-hidden="true">${zone}${levels}${candles}<polyline class="sk-vwap" points="${vwap}"/></svg>`;
}

/** The signal with the live price as the last candle's close (its high and low stretched to it). */
export function withPrice(sig, price) {
  const bars = sig?.candles || [];
  if (!bars.length || !Number.isFinite(price)) return sig;
  const [o, h, l] = bars[bars.length - 1];
  return { ...sig, candles: [...bars.slice(0, -1), [o, Math.max(h, price), Math.min(l, price), price]] };
}

export const tone = change => (change >= 0 ? 'up' : 'down');
