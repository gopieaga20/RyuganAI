import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.window ??= { location: { hostname: 'localhost', port: '8001', protocol: 'http:', origin: 'http://localhost:8001' } };
const { lists } = await import('../js/indicator-page.js');

test('default and customized lists: an edited built-in is in both, a removed one can be restored', () => {
  const built = [['ema', 'EMA 9/21'], ['liq', 'Order block']];
  const saved = [{ name: 'EMA 9/21', settings: { strategy: 'ema' } }, { name: 'Mine', settings: { strategy: 'liq' } }];
  const l = lists(built, saved, ['liq']);
  assert.deepEqual(l.shown.map(b => [b.id, !!b.edited]), [['ema', true]]);
  assert.deepEqual(l.removed.map(b => b.id), ['liq']);
  const c = lists(built, saved, ['liq', '!liq']);                   // cleared: in neither section, and counted
  assert.deepEqual([c.shown.map(b => b.id), c.removed, c.cleared], [['ema'], [], 1]);
  assert.deepEqual(l.custom.map(p => [p.name, p.builtin]), [['EMA 9/21', true], ['Mine', false]]);
});
