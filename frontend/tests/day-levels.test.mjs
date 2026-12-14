import test from 'node:test';
import assert from 'node:assert/strict';
import { dayLevelLines, levelsOfDay, signalMarks, shortName, createLevelLines } from '../js/day-levels.js';

const L = { P: 100, R1: 110, S1: 90, R2: 120, S2: 80 };

test('the day has five lines, and the switches pick which', () => {
  assert.deepEqual(dayLevelLines(L).map(x => x.title), ['R2', 'R1', 'P', 'S1', 'S2']);
  assert.deepEqual(dayLevelLines(L, { pivot: true, levels: false }).map(x => x.title), ['P']);
  assert.deepEqual(dayLevelLines(null), []);
  assert.deepEqual(levelsOfDay({ pivot: 100, r1: 110, s1: 90, pdh: 115, pdl: 95 }), { P: 100, R1: 110, S1: 90, R2: 120, S2: 80 });
});

test('drawing again removes the lines drawn before', () => {
  const live = new Set();
  const series = { createPriceLine: o => { const line = { ...o }; live.add(line); return line; }, removePriceLine: l => live.delete(l) };
  const lines = createLevelLines(series);
  lines.draw(L);
  lines.draw({ ...L, P: 105 });
  assert.equal(live.size, 5);
  assert.deepEqual([...live].find(l => l.title === 'P').price, 105);
  lines.clear();
  assert.equal(live.size, 0);
});

test('each option chart gets the signals of its own side', () => {
  const candles = [{ ts: 1_000_000_000 }, { ts: 1_000_300_000 }];
  const trades = [{ dir: 1, signal_t: 1_000_000, strategy: 'A' }, { dir: -1, signal_t: 1_000_300 }];
  assert.deepEqual(signalMarks(trades, candles).map(m => m.text), ['A CE', 'CPR PE']);
  assert.deepEqual(signalMarks(trades, candles, -1).map(m => [m.text, m.shape]), [['CPR PE', 'arrowUp']]);
});

test('strategies signalling on the same candle share one mark', () => {
  const candles = [{ ts: 0 }, { ts: 300000 }];
  const trades = ['3. Trend Fib pullback (CE)', '7. EMA 9 + VWAP retest (CE)', 'OB', 'Extra one'].map(strategy => ({ strategy, dir: 1, signal_t: 300 }));
  assert.deepEqual(signalMarks(trades, candles).map(m => m.text), ['S3+S7+OB+1 more CE']);
  assert.equal(shortName('A very long saved setting'), 'A very long s…');
});
