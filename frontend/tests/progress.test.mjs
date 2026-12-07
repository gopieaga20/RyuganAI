import test from 'node:test';
import assert from 'node:assert/strict';
import { progressPct, elapsedText } from '../js/backtest-utils.js';

test('the loading bar fills by symbols done and sweeps when there is nothing to count', () => {
  assert.equal(progressPct('Loading 5-minute candles: NIFTY 50 (1 of 4)'), 0);
  assert.equal(progressPct('Loading 5-minute candles: TCS (3 of 4), long ranges take about a minute each'), 50);
  assert.equal(progressPct('Loading 5-minute candles: NIFTY 50 (1 of 1)'), null);
  assert.equal(progressPct('starting'), null);
  assert.equal(progressPct(undefined), null);
});

test('elapsed time reads as seconds, then minutes', () => {
  assert.equal(elapsedText(0), '0s');
  assert.equal(elapsedText(59.9), '59s');
  assert.equal(elapsedText(125), '2m 05s');
  assert.equal(elapsedText(-3), '0s');
});
