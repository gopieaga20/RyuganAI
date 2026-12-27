import test from 'node:test';
import assert from 'node:assert/strict';
import { fieldsFor } from '../js/strategy-form.js';
import { OWN_NAMES, OWN_SETTINGS, sltpText, liveProblem } from '../js/backtest-utils.js';

test('the four own strategies show only their own fields', () => {
  for (const key of Object.keys(OWN_NAMES)) {
    const keys = fieldsFor(key).map(f => f.key);
    assert.deepEqual(keys, ['tf', 'stop_mode', 'stop_pts', 'target_mode', 'target_pts', 'own_half', ...(key === 'r_smc' ? [] : ['own_trail']), ...(key === 'r_cpr' ? ['own_max_away', 'own_retest', 'own_skip_shapes', 'own_break'] : key === 'r_pivot' ? ['own_retest', 'own_break', 'own_body'] : key === 'r_orb' ? ['own_vol', 'own_colour', 'own_sr_near'] : key === 'r_cprorb' ? ['own_reverse'] : key === 'r_orbx' ? ['own_retest', 'own_buffer', 'own_inside'] : []), ...(key === 'r_orb' ? [] : ['own_pa_entry']), 'own_pa_exit']);   // no trailing was asked for SMC
  }
  assert.ok(fieldsFor('vwap').some(f => f.key === 'swing_on'));
});

test('their description and the live timeframes', () => {
  const text = sltpText({ ...OWN_SETTINGS, strategy: 'r_smc', unit: 'pts' });
  assert.match(text, /beyond the sweep candle/);
  assert.equal(liveProblem({ tf: 60 }), null);
  assert.match(liveProblem({ tf: 30 }), /live needs/);
});
