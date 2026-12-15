'use strict';
/** The target the app stores when a position has none (backend: 50 x the entry price, which a premium never reaches). */
export const hasNoTarget = p => p.type === 'LONG' && +p.entry_price > 0 && +p.tp >= +p.entry_price * 49;

/** A position or order whose stop and target are prices of the stock, not of the option. */
export const byStock = o => o.und_sl != null;
