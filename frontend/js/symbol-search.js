'use strict';
/* Search over [[symbol, name]] for the Chart page's stock list (pure, tested). */

/** Symbols that start with the text first, then those whose symbol or name contains it. Without text: the first `limit`. */
export function symbolMatches(list, text, limit = 60) {
  const q = String(text || '').trim().toUpperCase();
  if (!q) return list.slice(0, limit);
  const starts = [], holds = [];
  for (const row of list) {
    const [sym, name] = row;
    if (sym.toUpperCase().startsWith(q)) starts.push(row);
    else if (sym.toUpperCase().includes(q) || String(name).toUpperCase().includes(q)) holds.push(row);
  }
  return [...starts, ...holds].slice(0, limit);
}
