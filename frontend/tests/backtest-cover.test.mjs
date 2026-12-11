import test from 'node:test';
import assert from 'node:assert/strict';
import { istDate, coverText } from '../js/backtest-utils.js';

test('the date is India\'s, also in the early hours', () => {
  assert.equal(istDate(Date.UTC(2026, 11, 10, 19, 0)), '2026-12-11');       // 00:30 IST on the 11th
});

test('the result says how far the candles go and whether that day traded', () => {
  const to = Date.UTC(2026, 11, 11, 7, 45) / 1000;                           // 13:15 IST
  assert.equal(coverText(to, [{ day: '2026-12-10' }]), 'Candles tested up to 11 Dec 13:15: no trade on 11 Dec. ');
  assert.equal(coverText(to, [{ day: '2026-12-11' }]), 'Candles tested up to 11 Dec 13:15: 1 trade on 11 Dec. ');
  assert.equal(coverText(undefined, []), '');
});
