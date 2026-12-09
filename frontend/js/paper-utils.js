'use strict';
/** The target the app stores when a position has none (backend: 50 x the entry price, which a premium never reaches). */
export const hasNoTarget = p => p.type === 'LONG' && +p.entry_price > 0 && +p.tp >= +p.entry_price * 49;
