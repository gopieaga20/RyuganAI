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

/** NIFTY08DEC2625900CE -> "NIFTY 08DEC2026 25900 CE". */
export function contractTitle(symbol) {
  const c = parseOptionSymbol(symbol);
  return c ? `${c.underlying} ${c.expiry} ${c.strike} ${c.type}` : String(symbol || '');
}
