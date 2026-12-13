import test from 'node:test';
import assert from 'node:assert/strict';
import { inUnit, convertDistance, DOC_SETTINGS } from '../js/backtest-utils.js';

test("a strategy's own distances follow the unit picked", () => {
  const pct = inUnit(DOC_SETTINGS, 'pct');
  assert.equal(pct.doc_near, 0.04);
  assert.equal(convertDistance(pct.doc_near, 'pts'), 10);
  assert.equal(pct.max_trades, DOC_SETTINGS.max_trades);
  assert.deepEqual(inUnit(DOC_SETTINGS, 'pts'), DOC_SETTINGS);
});
