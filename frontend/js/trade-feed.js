'use strict';
/* The paper trades the charts mark (GET /api/paper/trades), read at most every few seconds however many charts ask. */
import { CONFIG } from './config.js';

const FRESH_MS = 8000;
let cache = { at: 0, trades: [], pending: null };

/** Open positions and the last days' closed trades; the last good answer when the server cannot be reached (a chart should not lose its marks for that). */
export async function paperTrades() {
  if (Date.now() - cache.at < FRESH_MS) return cache.trades;
  cache.pending ||= (async () => {
    try {
      const r = await fetch(`${CONFIG.PROXY_BASE || ''}/api/paper/trades?days=5`, { cache: 'no-store' });
      if (r.ok) cache = { ...cache, at: Date.now(), trades: (await r.json()).trades || [] };
    } catch { /* keep the last answer */ }
    cache.pending = null;
    return cache.trades;
  })();
  return cache.pending;
}
