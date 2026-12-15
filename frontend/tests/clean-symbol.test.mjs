import test from 'node:test';
import assert from 'node:assert/strict';
import { cleanSymbol } from '../js/symbols.js';

test('an option name typed with spaces is joined; other names keep theirs', () => {
  assert.equal(cleanSymbol('CAMS29DEC26750 PE'), 'CAMS29DEC26750PE');
  assert.equal(cleanSymbol(' cams 29dec26 750 pe '), 'CAMS29DEC26750PE');
  assert.equal(cleanSymbol('nifty 50'), 'NIFTY 50');
  assert.equal(cleanSymbol('BANKNIFTY 48000 CE'), 'BANKNIFTY 48000 CE');
});
