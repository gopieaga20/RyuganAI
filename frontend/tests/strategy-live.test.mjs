import test from 'node:test';
import assert from 'node:assert/strict';
import { liveProblem } from '../js/backtest-utils.js';

test('only 5-minute settings without the sector check can run live', () => {
  assert.equal(liveProblem({ tf: 5, sectors: 'off' }), null);
  assert.equal(liveProblem({ strategy: 'cpr_vwap' }), null);
  assert.equal(liveProblem({ tf: 3 }), null);
  assert.equal(liveProblem({ tf: 1, strategy: 'vwap_sr' }), null);
  assert.match(liveProblem({ tf: 15 }), /15-minute/);
  assert.match(liveProblem({ tf: 5, sectors: 'two' }), /sector/);
  assert.ok(liveProblem(undefined));
});
