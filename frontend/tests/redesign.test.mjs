import test from 'node:test';
import assert from 'node:assert/strict';
import { sparkPoints, arrange, tone } from '../js/home-utils.js';
import { symbolMatches } from '../js/symbol-search.js';
import { fieldsFor, fieldValue, collect } from '../js/strategy-form.js';
import { resample } from '../js/candles.js';

test("a card's line always includes yesterday's close", () => {
  assert.deepEqual(sparkPoints([10, 12], 11, 100, 36, 2), { points: '0,34 100,2', base: 18 });
  assert.equal(sparkPoints([10], 11).points, '');
});

test('cards are searched and sorted', () => {
  const stocks = [{ symbol: 'ITC', name: 'ITC', change_pct: -1 }, { symbol: 'TCS', name: 'TCS', change_pct: 2 }];
  assert.deepEqual(arrange(stocks, '', 'up').map(s => s.symbol), ['TCS', 'ITC']);
  assert.deepEqual(arrange(stocks, 'it').map(s => s.symbol), ['ITC']);
  assert.equal(tone(0), 'up');
});

test('the stock list puts symbols starting with the text first', () => {
  const list = [['ABSBIN', 'x'], ['SBIN', 'State Bank'], ['ITC', 'ITC']];
  assert.deepEqual(symbolMatches(list, 'sbi').map(r => r[0]), ['SBIN', 'ABSBIN']);
  assert.equal(symbolMatches(list, '').length, 3);
});

test("a strategy's settings are read back with their types, keeping what the form does not show", () => {
  const settings = { strategy: 'ema', ema_buffer: 2, qty: 3, name: 'n' };
  const values = { tf: '3', stop_pts: '25', ema_buffer: '4', target_mode: 'rr' };
  assert.deepEqual(collect('ema', settings, k => values[k]), { strategy: 'ema', qty: 3, ema_buffer: 4, tf: 3, stop_pts: 25, target_mode: 'rr' });
  assert.ok(fieldsFor('doc_gap_ce').some(f => f.key === 'doc_swing'));
  assert.equal(fieldValue({ key: 'tf' }, {}, { tf: 5 }), 5);
});

test('three-minute candles are built from one-minute ones, from 09:15', () => {
  const at = m => Date.UTC(2026, 11, 14, 3, 45 + m);                       // 03:45 UTC = 09:15 IST
  const got = resample([0, 1, 2, 3].map(m => ({ ts: at(m), o: m, h: m + 1, l: m - 1, c: m, v: 1 })), 3);
  assert.deepEqual(got.map(c => [c.o, c.h, c.l, c.c, c.v]), [[0, 3, -1, 2, 3], [3, 4, 2, 3, 1]]);
});
