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

test('the settings form converts every distance and back', async () => {
  const { toUnit, formHtml, labelFor } = await import('../js/strategy-form.js');
  const points = { strategy: 'r_cpr', stop_pts: 30, target_pts: 60, own_max_away: 50, own_vol: 1.5, max_trades: 3 };
  const pct = toUnit(points, 'pct', { room_min: 10 });
  assert.deepEqual([pct.unit, pct.stop_pts, pct.target_pts, pct.own_max_away, pct.room_min, pct.own_vol, pct.max_trades], ['pct', 0.12, 0.24, 0.2, 0.04, 1.5, 3]);
  const back = toUnit(pct, 'pts', { room_min: 10 });
  assert.deepEqual([back.stop_pts, back.target_pts, back.own_max_away], [30, 60, 50]);
  assert.equal(labelFor({ key: 'stop_pts', label: 'Stop (points)' }, 'pct'), 'Stop (% of price)');
  assert.match(formHtml({ strategy: 'r_cpr', unit: 'pct' }, { stop_pts: 30 }, 'x', v => v), /id="x-stop_pts"[^>]*value="0.12"/);
});

test("a symbol's own points convert at its price; the search lists indices and stocks", async () => {
  assert.equal(convertDistance(0.12, 'own', 84000), 100.8);
  assert.equal(convertDistance(100.8, 'pct', 84000), 0.12);
  const { matches, INDICES } = await import('../js/symbol-picker.js');
  const items = [...INDICES, { symbol: 'TATASTEEL', name: 'Tata Steel' }, { symbol: 'RELIANCE', name: 'Reliance Industries' }];
  assert.deepEqual(matches(items, 'sen').map(i => i.symbol), ['SENSEX']);
  assert.deepEqual(matches(items, 'bankni').map(i => i.symbol), ['BANK NIFTY']);
  assert.deepEqual(matches(items, 'steel').map(i => i.symbol), ['TATASTEEL']);
  const { toUnit, formHtml } = await import('../js/strategy-form.js');
  assert.deepEqual(toUnit({ unit: 'own', stop_pts: 100 }, 'pct'), { unit: 'own', stop_pts: 100 });
  assert.match(formHtml({ strategy: 'r_cpr', unit: 'own', stop_pts: 100 }, {}, 'x', v => v), /Stop \(points\)/);
});
