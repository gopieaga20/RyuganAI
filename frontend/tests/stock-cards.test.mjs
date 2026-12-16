import test from 'node:test';
import assert from 'node:assert/strict';
import { arrange, sides, candleSvg, withPrice } from '../js/home-utils.js';

const card = (symbol, change, signal) => ({ symbol, name: symbol, change, change_pct: change, signal });

test('cards are split by their signal, or by the change while there is none', () => {
  const [bull, bear] = sides([card('A', -1, { bias: 'BULLISH' }), card('B', 2), card('C', -2), card('D', 1, { bias: 'BEARISH' })]);
  assert.deepEqual([bull.map(c => c.symbol), bear.map(c => c.symbol)], [['A', 'B'], ['C', 'D']]);
});

test('most checks agreeing comes first', () => {
  const list = arrange([card('A', 9, { agree: 3 }), card('B', 1, { agree: 5 }), card('C', 2)], '', 'score');
  assert.deepEqual(list.map(c => c.symbol), ['B', 'A', 'C']);
});

test('the chart draws the candles and only the levels near them', () => {
  const sig = { candles: [[10, 11, 9, 10.5], [10.5, 12, 10, 11.5]], vwap: [10.2, 10.6], zone: [10.3, 10.6] };
  const svg = candleSvg(sig, [{ name: 'R1', value: 12.5, cls: 'r' }, { name: 'S1', value: 2, cls: 's' }]);
  assert.match(svg, />R1</);
  assert.doesNotMatch(svg, />S1</);
  assert.equal((svg.match(/<g class/g) || []).length, 2);
  assert.doesNotMatch(svg, /NaN|undefined/);
  assert.equal(candleSvg({ candles: [] }, []), '');
});

test('the live price moves the last candle only', () => {
  const sig = { candles: [[10, 11, 9, 10.5], [10.5, 12, 10, 11.5]] };
  assert.deepEqual(withPrice(sig, 13).candles, [[10, 11, 9, 10.5], [10.5, 13, 10, 13]]);
  assert.deepEqual(sig.candles[1], [10.5, 12, 10, 11.5]);
  assert.equal(withPrice({ candles: [] }, 5).candles.length, 0);
});
