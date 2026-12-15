import test from 'node:test';
import assert from 'node:assert/strict';
import { indicatorMarks, WARMUP } from '../js/indicator-marks.js';

const bars = closes => closes.map((c, i) => ({ ts: (1_700_000_000 + i * 300) * 1000, c }));

test('the VWAP crossing is marked once, up under the bar and down over it', () => {
  const cs = bars([9, 11, 12, 9]);
  const vwap = [10, 10, 10, 10];
  const m = indicatorMarks(cs, { vwap });
  assert.deepEqual(m.map(x => [x.text, x.position]), [['VWAP ↑', 'belowBar'], ['VWAP ↓', 'aboveBar']]);
  assert.equal(m[0].time, cs[1].ts / 1000 + 19800);
});

test('the EMA crossing is marked on the bar where the fast line changes side, not during warm-up', () => {
  const cs = bars(Array(WARMUP + 4).fill(1));
  const fast = cs.map((_, i) => (i < WARMUP + 1 ? 1 : 3)), slow = cs.map(() => 2);
  fast[0] = 3; fast[1] = 1;                                              // a cross at bar 1 is inside the warm-up: ignored
  const m = indicatorMarks(cs, { fast, slow });
  assert.deepEqual(m.map(x => x.text), ['EMA ↑']);
  assert.equal(m[0].time, cs[WARMUP + 1].ts / 1000 + 19800);
});

test('the CPR break uses that session\'s top and bottom, and nothing crosses over a new session', () => {
  const cs = bars([10, 12, 12, 7]);
  const cpr = () => ({ top: 11, bottom: 8 });
  assert.deepEqual(indicatorMarks(cs, { cpr }).map(x => x.text), ['CPR ↑', 'CPR ↓']);
  const day = c => (c.ts === cs[2].ts || c.ts === cs[3].ts ? 'B' : 'A');
  assert.deepEqual(indicatorMarks(cs, { cpr, day }).map(x => x.text), ['CPR ↑', 'CPR ↓']);            // bar 2 starts a session: its step from bar 1 is skipped
  assert.deepEqual(indicatorMarks(bars([12, 7]), { cpr, day: c => c.ts }), []);
});

test('with nothing to compare against there are no marks', () => {
  assert.deepEqual(indicatorMarks(bars([1, 2, 3])), []);
  assert.deepEqual(indicatorMarks([], { fast: [], slow: [] }), []);
});
