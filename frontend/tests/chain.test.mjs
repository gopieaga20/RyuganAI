import test from 'node:test';
import assert from 'node:assert/strict';
import { chainList, atmStrike, contractTitle } from '../js/chain-utils.js';

test('the watchlist becomes option underlyings, Sensex included, without repeats', () => {
  assert.deepEqual(chainList(['NIFTY 50', 'BANK NIFTY', 'SENSEX', 'RELIANCE', 'HDFC BANK', 'HDFCBANK']).map(x => x.und),
    ['NIFTY', 'BANKNIFTY', 'SENSEX', 'RELIANCE', 'HDFCBANK']);
});

test('at the money and contract names', () => {
  const rows = [{ strike: 25850 }, { strike: 25900 }, { strike: 25950 }];
  assert.equal(atmStrike(rows, 25921), 25900);
  assert.equal(atmStrike(rows, null), 25900);
  assert.equal(atmStrike([], 1), null);
  assert.equal(contractTitle('NIFTY08DEC2625900CE'), 'NIFTY 08DEC2026 25900 CE');
  assert.equal(contractTitle('SENSEX10DEC2677000PE'), 'SENSEX 10DEC2026 77000 PE');
});
