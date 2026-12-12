import test from 'node:test';
import assert from 'node:assert/strict';
import { vwmaOnCandles } from '../js/day-levels.js';
import { sltpText, volumeText, VWMA_SETTINGS } from '../js/backtest-utils.js';

const candles = [0, 1, 2].map(i => ({ ts: (1000 + i * 300) * 1000 }));
const lines = { tf: 5, points: [{ t: 1300, fast: 2, slow: 1 }, { t: 1600, fast: 3, slow: 2 }] };

test('the lines sit on the chart candles of the same timeframe only', () => {
  assert.deepEqual(vwmaOnCandles(lines, candles).map(p => [p.time, p.fast, p.slow]), [[1300 + 19800, 2, 1], [1600 + 19800, 3, 2]]);
  assert.deepEqual(vwmaOnCandles(lines, candles.map((c, i) => ({ ts: c.ts + i * 600000 }))), []);
  assert.deepEqual(vwmaOnCandles(null, candles), []);
});

test('the settings read in plain words, and short future volume is said', () => {
  assert.match(sltpText({ ...VWMA_SETTINGS, strategy: 'vwma', vwma_buffer: 10, unit: 'pts' }), /stop 10 pts beyond the crossover candle · exit at a candle closing past the VWMA/);
  assert.equal(volumeText({ NIFTY: '2026-09-01' }, '2026-06-01'), 'NIFTY: no trades before 2026-09-01, the first day its future has volume. ');
  assert.equal(volumeText({ NIFTY: '2026-09-01' }, '2026-10-01'), '');
});
