import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.window = { location: { protocol: 'http:' } };
const { builtinSettings, chosenSettings, cleanChoice } = await import('../js/chart-strategy.js');
const { emaLines } = await import('../js/day-levels.js');

test('a built-in strategy is set up as the Backtest page sets it up', () => {
  assert.deepEqual(builtinSettings('cpr'), { strategy: 'cpr' });
  assert.equal(builtinSettings('ema').target_mode, 'cross');
  assert.equal(builtinSettings('liq').stop_mode, 'rule');
  assert.equal(builtinSettings('vwap_sr').tf, 1);
  assert.equal(builtinSettings('vwap').tf, 5);
});

test('the picked value gives that strategy, a saved one by its name, else your own', () => {
  const saved = [{ name: 'A: 1', settings: { strategy: 'smc', tf: 3 } }];
  assert.deepEqual(chosenSettings('saved:A: 1', saved), { strategy: 'smc', tf: 3, name: 'A: 1' });
  assert.equal(chosenSettings('builtin:ema', saved, () => 'EMA 9/21').name, 'EMA 9/21');
  assert.equal(chosenSettings('', saved), null);
  assert.equal(chosenSettings('saved:gone', saved), null);
});

test('the CPR sweep is not offered: a browser that remembered it starts on All applied', () => {
  assert.equal(cleanChoice('builtin:cpr'), 'all');
  assert.equal(cleanChoice(null), 'all');
  assert.equal(cleanChoice(''), 'all');
  assert.equal(cleanChoice('builtin:ema'), 'builtin:ema');
  assert.equal(cleanChoice('saved:My setting'), 'saved:My setting');
});

test('the EMA lines start at the first close and follow it', () => {
  const { fast, slow } = emaLines([{ c: 10 }, { c: 20 }]);
  assert.deepEqual(fast, [10, 12]);
  assert.ok(slow[1] > 10 && slow[1] < fast[1]);
});
