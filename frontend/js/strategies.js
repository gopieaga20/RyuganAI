'use strict';
/* The strategy slot. No strategy is installed: every evaluation says WAIT, so the dashboard, scanner and chart make no calls.
 * A new strategy goes here (and, identically, in backend/strategy_vote.py, which the auto-trader uses): list it in STRATEGIES and
 * make evaluate() return call 'BUY CE' / 'BUY PE' with confidence, votes [{id, name, weight, vote, reason}] and levels {entry, sl, t1, t2}.
 * Pure functions, no DOM. */

export const STRATEGIES = [];
export const PCR_BULL = 0.7, PCR_BEAR = 0.5;     // how the option-chain pane reads the open-interest PCR (display only)

const NO_STRATEGY = 'No strategy installed';

export function evaluate(candles) {
  const last = candles?.[candles.length - 1];
  return { ok: !!last, reason: NO_STRATEGY, votes: [], call: 'WAIT', confidence: 0, score: 0, maxScore: 0, price: last?.c, ts: last?.ts };
}

/** Primary timeframe decides; the faster timeframe must not disagree. */
export function combine(primary, confirm) {
  if (!primary?.ok) return { ...(primary || {}), call: 'WAIT', confidence: 0, note: primary?.reason || 'No data' };
  const out = { ...primary, note: primary.reason || '' };
  if (!confirm?.ok || primary.call === 'WAIT') return out;
  const opposite = (primary.call === 'BUY CE' && confirm.call === 'BUY PE') || (primary.call === 'BUY PE' && confirm.call === 'BUY CE');
  if (opposite) return { ...out, call: 'WAIT', confidence: 40, note: `${primary.call} on the slower chart is contradicted by ${confirm.call} on the faster chart` };
  if (confirm.call === primary.call) return { ...out, confidence: Math.min(97, primary.confidence + 5), note: 'Both timeframes agree' };
  return out;
}
