import test from 'node:test';
import assert from 'node:assert/strict';
import { pickTrade, boxOf, spread, roomFor } from '../js/trade-box.js';

const T0 = Date.UTC(2026, 11, 28, 4, 0) / 1000;                 // 09:30 IST
const candles = Array.from({ length: 10 }, (_, i) => ({ ts: (T0 + i * 300) * 1000 }));
const plan = [{ name: 'TP1', price: 110, book: true }, { name: 'TP2', price: 120, book: true }, { name: 'TP3', price: 130, book: false }];
const trade = { entry_t: T0 + 600, exit_t: T0 + 1800, entry: 100, stop: 90, why: 'Target', parts: [{ t: T0 + 1200, price: 110 }], plan };

test('the latest trade of the day shown is drawn, and only one with levels', () => {
  const later = { ...trade, entry_t: T0 + 2100 };
  assert.equal(pickTrade([later, trade], candles), later);
  assert.equal(pickTrade([later, trade], candles.slice(0, 5)), trade);                     // bar replay: the later one has not happened
  assert.equal(pickTrade([{ ...trade, plan: undefined }], candles), null);
  assert.equal(pickTrade([{ ...trade, entry_t: T0 - 86400 }], candles), null);             // yesterday's
});

test('the box ends at the exit, and an open trade runs to the last candle', () => {
  const b = boxOf(trade, candles);
  assert.deepEqual([b.from, b.to, b.closed], [2, 6, true]);
  assert.deepEqual(b.rows.map(r => r.text), ['✓ TP1 110.00', '✓ TP2 120.00', '◆ TP3 130.00 (guide)', '▶ Entry 100.00', '✕ SL 90.00']);
  const open = boxOf({ ...trade, why: 'end of data', parts: [], exit_t: candles[9].ts / 1000 }, candles);
  assert.deepEqual([open.to, open.closed, open.rows[0].text], [9, false, '◆ TP1 110.00']);
});

test('in replay the exit and the booked targets are not given away', () => {
  const b = boxOf(trade, candles.slice(0, 4));
  assert.deepEqual([b.to, b.closed, b.rows[0].text, b.rows[1].text], [3, false, '◆ TP1 110.00', '◆ TP2 120.00']);
  assert.equal(boxOf({ ...trade, stop: null }, candles), null);
});

test('tags never cover each other', () => {
  assert.deepEqual(spread([10, 100, 200], 20), [10, 100, 200]);
  const out = spread([50, 52, 48, 60, 300], 20), s = [...out].sort((a, b) => a - b);
  for (let i = 1; i < s.length; i++) assert.ok(s[i] - s[i - 1] >= 20 - 1e-9);
  assert.ok(out[2] < out[0] && out[0] < out[1] && out[1] < out[3] && out[4] === 300);
});

test('the room on the right fits the tags', () => {
  for (const [width, bars, tag] of [[1060, 150, 150], [245, 45, 92]]) {
    const room = roomFor(width, bars), each = width / (bars + room);
    assert.ok(room * each >= tag && room * each < width / 2);
  }
});
