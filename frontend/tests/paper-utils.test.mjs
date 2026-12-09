import test from 'node:test';
import assert from 'node:assert/strict';
import { hasNoTarget } from '../js/paper-utils.js';

test('a stored 50x entry price means the position has no target', () => {
  assert.equal(hasNoTarget({ type: 'LONG', entry_price: 222.9, tp: 11145 }), true);
  assert.equal(hasNoTarget({ type: 'LONG', entry_price: 222.9, tp: 260 }), false);
  assert.equal(hasNoTarget({ type: 'LONG', entry_price: 0, tp: 5 }), false);
  assert.equal(hasNoTarget({ type: 'SHORT', entry_price: 100, tp: 5000 }), false);
});
