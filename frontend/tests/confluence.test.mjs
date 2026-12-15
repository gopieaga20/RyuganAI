import test from 'node:test';
import assert from 'node:assert/strict';
import { hitText, rejectedList, rowsHtml, statusText } from '../js/confluence-utils.js';

const esc = s => String(s).replace(/</g, '&lt;');

test('the card says when nothing has been scanned or the list has no stock', () => {
  assert.match(statusText({ running: false, result: null }), /Not scanned/);
  assert.equal(statusText({ running: true }), 'Scanning…');
  assert.match(statusText({ result: { checked: 0 } }), /no stock/);
  assert.match(statusText({ result: { checked: 4, passed: 1, bar_t: 1, at: 1 } }), /1 of 4 stocks passed/);
});

test('rows label the levels as underlying and escape text', () => {
  const html = rowsHtml('CE (long)', [{ rank: 1, symbol: '<X', side: 'CE', atm: null, otm: null, entry_low: 1, entry_high: 2, target_1: 3, invalidation: 0.5,
    score: 60, hit: { rate: 0.5, hits: 1, signals: 2 }, why: 'w' }], esc);
  assert.match(html, /UL = underlying price/);
  assert.match(html, /&lt;X/);
  assert.match(html, /50% \(1\/2\)/);
  assert.match(rowsHtml('PE (short)', [], esc), /none/);
});

test('rejections are listed by name; no signals means no history', () => {
  assert.deepEqual(rejectedList({ TCS: 'b', ABB: 'a' }).map(x => x[0]), ['ABB', 'TCS']);
  assert.equal(hitText({ signals: 0, rate: null }), 'no history');
});
