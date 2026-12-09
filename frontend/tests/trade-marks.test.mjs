import test from 'node:test';
import assert from 'node:assert/strict';
import { underlyingOf, candleAt, tradeMarks, realStop, realTarget, mergeMarkers } from '../js/trade-marks.js';

const T0 = Date.UTC(2026, 11, 9, 4, 0);                                         // 09:30 IST
const candles = Array.from({ length: 12 }, (_, i) => ({ ts: T0 + i * 300000 }));        // 5-minute candles
const sec = i => (T0 + i * 300000) / 1000;
const SHIFT = 19800;
const trade = (o = {}) => ({ symbol: 'NIFTY15DEC2626000PE', und: 'NIFTY', side: 'PE', strike: 26000, type: 'LONG', qty: 130, entry: 222.9, entry_t: sec(2) + 60, sl: 171.05, tp: 280,
  exit: 250, exit_t: sec(6) + 30, reason: 'Target Hit', pnl: 3523, source: 'auto', open: false, ...o });

test('names map to the backend underlying', () => {
  assert.deepEqual(['NIFTY 50', '^NSEI', 'Bank Nifty', 'RELIANCE.NS', 'M&M', 'Sensex'].map(underlyingOf), ['NIFTY', 'NIFTY', 'BANKNIFTY', 'RELIANCE', 'M&M', 'SENSEX']);
});

test('a time maps to the candle it falls in, and not to one a day older', () => {
  assert.equal(candleAt(candles, T0 + 4 * 60000), 0);
  assert.equal(candleAt(candles, T0 + 7 * 60000), 1);
  assert.equal(candleAt(candles, T0 + 5 * 300000), 5);
  assert.equal(candleAt(candles, T0 - 1), -1);
  assert.equal(candleAt(candles, T0 + 30 * 3600e3), -1);
});

test('the placeholder stop and target are not drawn', () => {
  assert.equal(realStop({ sl: 0.05 }), null);
  assert.equal(realStop({ sl: 171.05 }), 171.05);
  assert.equal(realTarget({ entry: 222.9, tp: 11145 }), null);
  assert.equal(realTarget({ entry: 222.9, tp: 280 }), 280);
});

test("on the contract's own chart a trade has its entry, exit and entry / stop / target lines", () => {
  const { markers, segments } = tradeMarks([trade()], 'NIFTY15DEC2626000PE', candles);
  assert.deepEqual(markers.map(m => [m.time, m.position, m.text]), [
    [sec(2) + SHIFT, 'belowBar', 'AUTO Entry 222.90'], [sec(6) + SHIFT, 'aboveBar', 'AUTO TP 250.00 +₹3,523']]);
  assert.deepEqual(segments.map(s => [s.key.split('|')[2], s.value, s.from, s.to, s.title]), [
    ['entry', 222.9, sec(2) + SHIFT, sec(6) + SHIFT, ''], ['stop', 171.05, sec(2) + SHIFT, sec(6) + SHIFT, ''], ['target', 280, sec(2) + SHIFT, sec(6) + SHIFT, '']]);
});

test('an open trade runs to the latest candle and its lines are labelled', () => {
  const { markers, segments } = tradeMarks([trade({ open: true, exit: null, exit_t: null, pnl: null, source: 'manual', tp: 11145 })], 'NIFTY15DEC2626000PE', candles);
  assert.equal(markers.length, 1);
  assert.equal(markers[0].text, 'Entry 222.90');
  assert.deepEqual(segments.map(s => [s.title, s.to]), [['Entry', sec(11) + SHIFT], ['SL', sec(11) + SHIFT]]);        // no target: only a placeholder
});

test('on the underlying the option trade is marked by side and strike, with the prices in the words', () => {
  const { markers, segments } = tradeMarks([trade(), trade({ side: 'CE', symbol: 'NIFTY15DEC2626000CE', exit: 200, pnl: -2000, entry_t: sec(8), exit_t: sec(9), source: 'manual' })], 'NIFTY 50', candles);
  assert.equal(segments.length, 0);
  assert.deepEqual(markers.map(m => [m.position, m.text]), [
    ['aboveBar', 'AUTO PE 26000 in 222.90 · SL 171.05'], ['belowBar', 'AUTO PE 26000 out 250.00 +₹3,523'],
    ['belowBar', 'CE 26000 in 222.90 · SL 171.05'], ['aboveBar', 'CE 26000 out 200.00 -₹2,000']]);
});

test('other symbols and trades outside the candles are left out; a stock trade shows on its stock', () => {
  assert.deepEqual(tradeMarks([trade()], 'RELIANCE', candles), { markers: [], segments: [] });
  assert.equal(tradeMarks([trade({ entry_t: sec(0) - 3 * 86400, exit_t: sec(0) - 3 * 86400 + 600 })], 'NIFTY 50', candles).markers.length, 0);
  const stock = { symbol: 'RELIANCE', und: 'RELIANCE', side: null, strike: null, type: 'LONG', qty: 10, entry: 1300, entry_t: sec(1), sl: 1290, tp: 1330, exit: null, exit_t: null, open: true, source: 'manual' };
  assert.equal(tradeMarks([stock], 'RELIANCE.NS', candles).segments.length, 3);
});

test('marker lists merge in time order', () => {
  assert.deepEqual(mergeMarkers([{ time: 3 }, { time: 1 }], [{ time: 2 }]).map(m => m.time), [1, 2, 3]);
});
