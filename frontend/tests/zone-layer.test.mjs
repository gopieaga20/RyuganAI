import test from 'node:test';
import assert from 'node:assert/strict';
import { zoneBoxes, sweepMarks } from '../js/zone-layer.js';

const candles = [0, 300, 600, 900].map(s => ({ ts: (1000 + s) * 1000 }));
const zones = [{ kind: 'sweep', dir: 1, t: 1000 }, { kind: 'ob', dir: 1, from: 1000, to: 1900, top: 105, bottom: 100 },
  { kind: 'fvg', dir: -1, from: 1300, to: 1600, top: 110, bottom: 108 }];

test('boxes sit on the candles shown, with their colour and edge', () => {
  const got = zoneBoxes(zones, candles);
  assert.deepEqual(got.map(b => [b.label, b.from - 19800, b.to - 19800, b.dashed]), [['OB', 1000, 1900, false], ['FVG', 1300, 1600, true]]);
  assert.notEqual(got[0].rgb, got[1].rgb);
});

test('in replay nothing later than the last candle shows', () => {
  const shown = candles.slice(0, 2);
  assert.deepEqual(zoneBoxes(zones, shown).map(b => [b.label, b.to - 19800]), [['OB', 1300], ['FVG', 1300]]);
  assert.equal(sweepMarks(zones, shown).length, 1);
  assert.equal(zoneBoxes(undefined, shown).length, 0);
});
