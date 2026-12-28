'use strict';

const MONTHS = { JAN: 1, FEB: 2, MAR: 3, APR: 4, MAY: 5, JUN: 6, JUL: 7, AUG: 8, SEP: 9, OCT: 10, NOV: 11, DEC: 12 };

/** A typed symbol: upper case, and an option contract written with spaces ("CAMS29DEC26750 PE") is joined up. "NIFTY 50" keeps its space. */
export function cleanSymbol(raw) {
  const sym = String(raw || '').trim().toUpperCase();
  const joined = sym.replace(/\s+/g, '');
  return parseOptionSymbol(joined) ? joined : sym;
}

/** Whether a watchlist (an array of names) already holds a symbol: "HDFC BANK" and "HDFCBANK", "BANK NIFTY" and "BANKNIFTY" are the same. */
export const inWatchlist = (list, sym) => {
  const key = s => String(s || '').replace(/\s+/g, '').replace(/\.NS$/i, '').toUpperCase();
  return (list || []).some(x => key(x) === key(sym));
};

/** The list the server fills with the day's movers: it is replaced every morning, so it is not one of the user's own lists. */
export const MOVERS_LIST = 'Movers 9:20';

/** Every symbol in the user's own watchlists, in order (the movers list left out). */
export const ownSymbols = lists => Object.entries(lists || {}).filter(([name]) => name !== MOVERS_LIST).flatMap(([, syms]) => syms || []);

/** The user's own list a new symbol goes to: the one showing, else the first of their own, else a new "My watchlist". */
export const listToAddTo = (lists, active) => (active !== MOVERS_LIST && lists?.[active] ? active : Object.keys(lists || {}).find(n => n !== MOVERS_LIST) || 'My watchlist');

/** Split a real contract symbol like NIFTY27OCT2623100CE into its parts, or null if it isn't one. */
export function parseOptionSymbol(raw) {
  const m = String(raw || '').trim().toUpperCase().match(/^([A-Z0-9][A-Z0-9&-]*?)(\d{2})([A-Z]{3})(\d{2})(\d+)(CE|PE)$/);
  if (!m || !MONTHS[m[3]]) return null;
  return { underlying: m[1], expiry: `${m[2]}${m[3]}20${m[4]}`, strike: Number(m[5]), type: m[6] };
}
