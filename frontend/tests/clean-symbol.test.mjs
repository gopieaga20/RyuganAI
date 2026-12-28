import test from 'node:test';
import assert from 'node:assert/strict';
import { cleanSymbol } from '../js/symbols.js';

test('an option name typed with spaces is joined; other names keep theirs', () => {
  assert.equal(cleanSymbol('CAMS29DEC26750 PE'), 'CAMS29DEC26750PE');
  assert.equal(cleanSymbol(' cams 29dec26 750 pe '), 'CAMS29DEC26750PE');
  assert.equal(cleanSymbol('nifty 50'), 'NIFTY 50');
  assert.equal(cleanSymbol('BANKNIFTY 48000 CE'), 'BANKNIFTY 48000 CE');
});

test('a watchlist holds a symbol however its spaces and suffix are written', async () => {
  const { inWatchlist } = await import('../js/symbols.js');
  const list = ['NIFTY 50', 'BANK NIFTY', 'HDFC BANK', 'RELIANCE'];
  assert.ok(inWatchlist(list, 'BANKNIFTY') && inWatchlist(list, 'hdfcbank') && inWatchlist(list, 'RELIANCE.NS') && inWatchlist(list, 'NIFTY 50'));
  assert.ok(!inWatchlist(list, 'TCS') && !inWatchlist([], 'TCS') && !inWatchlist(undefined, 'TCS'));
});

test('a symbol is added to an own list, never to the movers list the server replaces every morning', async () => {
  const { ownSymbols, listToAddTo, MOVERS_LIST } = await import('../js/symbols.js');
  const lists = { [MOVERS_LIST]: ['YESBANK'], Mine: ['TCS'], Other: ['ITC'] };
  assert.deepEqual(ownSymbols(lists), ['TCS', 'ITC']);
  assert.equal(listToAddTo(lists, 'Other'), 'Other');
  assert.equal(listToAddTo(lists, MOVERS_LIST), 'Mine');
  assert.equal(listToAddTo({ [MOVERS_LIST]: [] }, MOVERS_LIST), 'My watchlist');
});
