import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.window = { location: { protocol: 'http:' } };
const { builtinSettings, chosenSettings, cleanChoice, listValues } = await import('../js/chart-strategy.js');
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

test('the two lists: one holds the choice, the other is empty', () => {
  const builtins = [['ema', 'EMA 9/21'], ['fib', 'Fibonacci']];
  assert.deepEqual(listValues('all', ['Mine'], builtins), { saved: 'all', builtin: '' });
  assert.deepEqual(listValues('saved:Mine', ['Mine'], builtins), { saved: 'saved:Mine', builtin: '' });
  assert.deepEqual(listValues('builtin:ema', ['Mine'], builtins), { saved: '', builtin: 'builtin:ema' });
  assert.deepEqual(listValues('builtin:ema', ['EMA 9/21'], builtins), { saved: 'saved:EMA 9/21', builtin: '' });      // saved under its own name
  assert.deepEqual(listValues('saved:Gone', [], builtins), { saved: 'all', builtin: '' });
  assert.deepEqual(listValues('builtin:nothing', [], builtins), { saved: 'all', builtin: '' });
});

test('S8 starts with the market, the other own strategies at their usual time', () => {
  assert.equal(builtinSettings('r_ce').first_entry, '09:15');
  assert.equal(builtinSettings('r_orbx').first_entry, '09:30');
});
