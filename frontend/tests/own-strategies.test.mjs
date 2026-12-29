import test from 'node:test';
import assert from 'node:assert/strict';
import { fieldsFor, formHtml, collect } from '../js/strategy-form.js';
import { readFileSync } from 'node:fs';
import { OWN_NAMES, OWN_SETTINGS, CE_SETTINGS, sltpText, liveProblem, formProblem } from '../js/backtest-utils.js';

test('the four own strategies show only their own fields', () => {
  for (const key of Object.keys(OWN_NAMES).filter(k => k !== 'r_ce')) {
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

test('S8: every setting is on both forms, with the same starting value', () => {
  const html = readFileSync(new URL('../index.html', import.meta.url), 'utf8');
  const keys = fieldsFor('r_ce').map(f => f.key);
  for (const [k, v] of Object.entries(CE_SETTINGS)) {
    assert.ok(keys.includes(k), k);
    const tag = html.match(new RegExp(`<(input|select)[^>]*id="cbt-${k.replaceAll('_', '-')}"[^>]*>(?:(?!</select>).)*`))?.[0];
    assert.ok(tag, k);
    if (typeof v === 'boolean') assert.equal(/ checked/.test(tag.split('>')[0]), v, k);
    else if (typeof v === 'string' || k === 'ce_htf_tf') assert.match(tag, new RegExp(`value="${v}" selected`));
    else assert.match(tag, new RegExp(` value="${v}"`));
  }
  assert.ok(!keys.some(k => k.startsWith('own_')));
});

test('S8: the chart form saves what was typed; targets must be in order', () => {
  const saved = collect('r_ce', { ...OWN_SETTINGS }, k => ({ ce_mult: '2.5', ce_htf_tf: '60', ce_adx: true, ce_stop: 'both', first_entry: '09:20' })[k]);
  assert.deepEqual([saved.ce_mult, saved.ce_htf_tf, saved.ce_adx, saved.ce_stop, saved.first_entry], [2.5, 60, true, 'both', '09:20']);
  assert.match(formHtml({ ...saved, unit: 'pts' }, {}, 'x', String), /type="time" id="x-first_entry" value="09:20"/);
  const form = { ...OWN_SETTINGS, strategy: 'r_ce', symbols: ['NIFTY 50'], start: '2026-12-01', end: '2026-12-02' };
  assert.equal(formProblem(form), null);
  assert.match(formProblem({ ...form, ce_tp1: 3 }), /farther/);
  assert.match(sltpText({ ...form, unit: 'pts', ce_book: 'thirds' }), /a third each at 1R, 2R and 3R/);
});

test('S8: the W / M wait and the wide-swing filter are off, described when on, and checked', () => {
  const form = { ...OWN_SETTINGS, strategy: 'r_ce', unit: 'pts', symbols: ['NIFTY 50'], start: '2026-12-01', end: '2026-12-02' };
  assert.doesNotMatch(sltpText(form), /W \(CE\)|span/);
  assert.match(sltpText({ ...form, ce_wm: true, ce_wide: 5 }), /waits for a W .*span over 5× ATR/);
  assert.match(formProblem({ ...form, ce_wm_wait: 2.5 }), /whole number/);
  assert.match(sltpText({ ...form, ce_conf: true }), /50% of its body beyond the line the signal broke/);
  assert.match(formProblem({ ...form, ce_conf_pct: 0 }), /% beyond/);
  assert.match(sltpText({ ...form, ce_near: true }), /no entry within 0\.25× ATR of the band/);
  assert.match(formProblem({ ...form, ce_near_wait: 0 }), /Near the line/);
});

test('S8 may take signals up to the 15:15 square-off, the others up to 15:00', async () => {
  const { formProblem: check } = await import('../js/backtest-utils.js');
  const at = (strategy, last_signal) => check({ symbols: ['SENSEX'], start: '2026-12-01', end: '2026-12-29', today: new Date('2026-12-30'), strategy, last_signal }) || '';
  assert.ok(!at('r_ce', '15:15').startsWith('No new trades'));
  assert.match(at('r_ce', '15:30'), /15:30 is outside.*09:30 to 15:15/);
  assert.match(at('r_ce', ''), /pick a time/);
  assert.match(at('r_orbx', '15:15'), /09:30 to 15:00/);
});
