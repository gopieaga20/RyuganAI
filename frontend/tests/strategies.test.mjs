import test from 'node:test';
import assert from 'node:assert/strict';
import { evaluate, combine, checklist, MIN_ADX } from '../js/strategies.js';

const T0 = Date.UTC(2026, 0, 5, 3, 45);
// deterministic pseudo-random so the fixtures never change
let seed = 7; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;

// A trend with pullbacks (a sine wave on top of a drift), like real swings; a perfectly straight line has no pivots.
function series(n, drift, amp = 2.2, noise = 0.6, step = 5) {
  const out = []; let base = 100, prev = 100;
  for (let i = 0; i < n; i++) {
    base += drift;
    const c = base + amp * Math.sin(i / 6) + (rnd() - 0.5) * noise, o = prev;
    const h = Math.max(o, c) + rnd() * noise * 0.4, l = Math.min(o, c) - rnd() * noise * 0.4;
    const ts = T0 + i * step * 60000;
    out.push({ ts, date: new Date(ts), o, h, l, c, v: 1000 + Math.floor(rnd() * 500) });
    prev = c;
  }
  return out;
}

test('too few candles gives a clear WAIT, not a crash', () => {
  const r = evaluate(series(30, 0.1));
  assert.equal(r.call, 'WAIT');
  assert.match(r.reason, /at least 60/);
});

test('the vote is the six-part setup, and the old strategies no longer vote', () => {
  seed = 7;
  const r = evaluate(series(160, 0.25, 2.2, 0.6, 15));
  assert.deepEqual(r.votes.map(v => v.id), ['emavwap', 'rsi', 'sr', 'pohlc', 'trendline', 'pattern']);
  const daily = evaluate(series(160, 0.25), { intraday: false });
  assert.deepEqual(daily.votes.map(v => v.id), ['rsi', 'trendline', 'pattern']);            // VWAP and previous-day levels are intraday measures
});

test('a strong steady uptrend calls BUY CE and a downtrend BUY PE, with levels on the right side', () => {
  let ce = null, pe = null;
  seed = 7; const up = series(220, 0.25, 2.2, 0.6, 15);
  for (let e = 60; e < up.length && !ce; e++) { const r = evaluate(up.slice(0, e + 1)); if (r.call === 'BUY CE') ce = r; }
  seed = 7; const dn = series(220, -0.25, 2.2, 0.6, 15);
  for (let e = 60; e < dn.length && !pe; e++) { const r = evaluate(dn.slice(0, e + 1)); if (r.call === 'BUY PE') pe = r; }
  assert.ok(ce && ce.levels.sl < ce.price && ce.levels.t1 > ce.price);
  assert.ok(pe && pe.levels.sl > pe.price && pe.levels.t1 < pe.price);
  assert.equal(ce.votes.find(v => v.id === 'emavwap').vote, 1);
  assert.equal(ce.votes.find(v => v.id === 'rsi').vote, 1);
});

test('a sideways market does not produce a call', () => {
  seed = 7;
  assert.equal(evaluate(series(160, 0), { intraday: false }).call, 'WAIT');
});

test('checklist: core must agree, two confirming parts, none against', () => {
  const V = o => Object.entries(o).map(([id, vote]) => ({ id, name: id, vote, weight: 1 }));
  assert.equal(checklist(V({ emavwap: 1, rsi: 1, sr: 0, pohlc: 1, trendline: 1, pattern: 0 })).dir, 1);
  assert.equal(checklist(V({ emavwap: 1, rsi: 1, sr: 0, pohlc: 1, trendline: 0, pattern: 0 })).dir, 0);
  assert.equal(checklist(V({ emavwap: 1, rsi: 1, sr: -1, pohlc: 1, trendline: 1, pattern: 1 })).dir, 0);
  assert.equal(checklist(V({ emavwap: 1, rsi: -1, sr: 1, pohlc: 1, trendline: 1, pattern: 1 })).dir, 0);
  assert.equal(checklist(V({ emavwap: -1, rsi: -1, pattern: -1, trendline: -1 })).dir, -1);
});

test('combine: faster timeframe disagreeing cancels the call; agreeing adds confidence', () => {
  const ce = { ok: true, call: 'BUY CE', confidence: 70 }, pe = { ok: true, call: 'BUY PE', confidence: 70 };
  assert.equal(combine(ce, pe).call, 'WAIT');
  const both = combine(ce, { ok: true, call: 'BUY CE', confidence: 60 });
  assert.equal(both.call, 'BUY CE');
  assert.equal(both.confidence, 75);
  assert.equal(combine(ce, { ok: true, call: 'WAIT' }).call, 'BUY CE');
});

test('PCR votes only when the live option chain gives one', async () => {
  const { pcrVote } = await import('../js/strategies.js');
  assert.equal(pcrVote(0.7).vote, 1); assert.equal(pcrVote(1.35).vote, 1); assert.equal(pcrVote(0.49).vote, -1); assert.equal(pcrVote(0.5).vote, 0); assert.equal(pcrVote(0.69).vote, 0);
  seed = 7;
  const c = series(160, 0.25, 2.2, 0.6, 15);
  assert.ok(!evaluate(c).votes.some(v => v.id === 'pcr'));                         // no chain: left out, not a neutral vote
  assert.equal(evaluate(c, { pcr: 0.75 }).votes.find(v => v.id === 'pcr').vote, 1);
  assert.ok(!evaluate(c, { pcr: 1.4, disable: ['pcr'] }).votes.some(v => v.id === 'pcr'));
  assert.ok(!evaluate(c, { pcr: NaN }).votes.some(v => v.id === 'pcr'));
});
