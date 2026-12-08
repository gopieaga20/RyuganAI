import test from 'node:test';
import assert from 'node:assert/strict';
import { chainList, atmStrike, contractTitle, marketOpen, liveBar } from '../js/chain-utils.js';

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

const ist = (h, m, s = 0, day = 8) => Date.UTC(2026, 11, day, h, m, s) - 19800000;

test('a live price moves the last candle, then starts the next one', () => {
  const last = { ts: ist(10, 0), o: 100, h: 105, l: 99, c: 101, v: 500 };
  assert.deepEqual(liveBar(last, 108, ist(10, 4, 59), 5), { ...last, h: 108, c: 108 });
  assert.deepEqual(liveBar(last, 97, ist(10, 5, 1), 5), { ts: ist(10, 5), o: 97, h: 97, l: 97, c: 97, v: 0 });
  assert.equal(liveBar({ ...last, ts: ist(10, 15) }, 102, ist(10, 40), 60).ts, ist(10, 15));    // hourly candles start at 09:15
  assert.equal(liveBar(last, 102, ist(15, 30), 5).ts, ist(15, 25));                              // nothing starts after the close
});

test('a live price is ignored when the market is closed or there is no price', () => {
  const last = { ts: ist(15, 25, 0, 7), o: 1, h: 1, l: 1, c: 1 };
  assert.equal(liveBar(last, 5, ist(8, 0), 5), null);
  assert.equal(liveBar(last, null, ist(10, 0), 5), null);
  assert.equal(liveBar(last, 5, ist(10, 0), 1440), null);                                        // today's daily candle is not there yet
  assert.equal(marketOpen(ist(10, 0)), true);
  assert.equal(marketOpen(ist(10, 0, 0, 12)), false);                                            // a Saturday
});

test('following the money moves strike only once the price is clearly nearer another', async () => {
  const { followStrike } = await import('../js/chain-utils.js');
  const rows = [{ strike: 25900 }, { strike: 25950 }, { strike: 26000 }];
  assert.equal(followStrike(rows, 25951, null), 25950);          // nothing shown yet: the money
  assert.equal(followStrike(rows, 25977, 25950), 25950);         // just past halfway: stay
  assert.equal(followStrike(rows, 25985, 25950), 26000);         // clearly nearer: move
  assert.equal(followStrike(rows, 25960, 25800), 25950);         // the shown strike is not in the chain
  assert.equal(followStrike(rows, NaN, 25900), 25950);           // no price: the middle row
});
