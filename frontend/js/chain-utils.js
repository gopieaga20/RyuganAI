'use strict';
/* Pure helpers for the Option chain page (no DOM, no network), unit-tested in frontend/tests. */
import { underlyingOf } from './scan-utils.js';
import { parseOptionSymbol } from './symbols.js';

/** The watchlist as option underlyings, in order and without repeats: [{ name (as the user sees it), und (the chain's name) }]. */
export function chainList(universe) {
  const seen = new Set(), out = [];
  for (const name of universe || []) {
    const und = underlyingOf(name).chain;
    if (und && !seen.has(und)) { seen.add(und); out.push({ name: name.toUpperCase().replace(/\.NS$/, ''), und }); }
  }
  return out;
}

/** The strike nearest the spot price (the middle row when there is no spot). */
export function atmStrike(rows, spot) {
  if (!rows?.length) return null;
  if (!Number.isFinite(spot)) return rows[Math.floor(rows.length / 2)].strike;
  return rows.reduce((best, r) => (Math.abs(r.strike - spot) < Math.abs(best - spot) ? r.strike : best), rows[0].strike);
}

/** The strike to keep charted while following the money: the one shown, until the price is clearly nearer another (a fifth of a strike step past halfway),
 *  so a price hovering between two strikes does not swap the charts back and forth. */
export function followStrike(rows, spot, current) {
  const atm = atmStrike(rows, spot);
  if (current == null || atm === current || !Number.isFinite(spot) || !rows.some(r => r.strike === current)) return atm;
  return Math.abs(spot - current) - Math.abs(spot - atm) > 0.2 * Math.abs(atm - current) ? atm : current;
}

/** NIFTY08DEC2625900CE -> "NIFTY 08DEC2026 25900 CE". */
export function contractTitle(symbol) {
  const c = parseOptionSymbol(symbol);
  return c ? `${c.underlying} ${c.expiry} ${c.strike} ${c.type}` : String(symbol || '');
}

const IST_MS = 19800000, DAY_MS = 86400000;

/** Weekdays from 09:15 to 15:30 India time. */
export function marketOpen(nowMs) {
  const d = new Date(nowMs + IST_MS), min = d.getUTCHours() * 60 + d.getUTCMinutes();
  return d.getUTCDay() % 6 !== 0 && min >= 555 && min <= 930;
}

/** The candle a live price belongs to: the last one with the price folded in, or a new one once its time is over. Candles are {ts (ms), o, h, l, c, v},
 *  `minutes` their length (intraday ones start at 09:15 India time; 1440 = daily). null outside market hours or without a candle to continue. */
export function liveBar(last, price, nowMs, minutes) {
  if (!last || !(price > 0) || !marketOpen(nowMs)) return null;
  const midnight = Math.floor((nowMs + IST_MS) / DAY_MS) * DAY_MS - IST_MS, open = midnight + 555 * 60000, step = minutes * 60000;
  const start = minutes >= 1440 ? (last.ts >= midnight ? last.ts : null) : open + Math.floor((Math.min(nowMs, open + 375 * 60000 - 1) - open) / step) * step;
  if (start == null || start < last.ts) return null;
  if (start === last.ts) return { ...last, c: price, h: Math.max(last.h, price), l: Math.min(last.l, price) };
  return { ts: start, o: price, h: price, l: price, c: price, v: 0 };
}
