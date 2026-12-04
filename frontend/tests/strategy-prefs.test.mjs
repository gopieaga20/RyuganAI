import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.window = { location: { protocol: 'http:' } };
const { disabledFrom, applySettings, getDisabled, getCallRule, isLiveAllowed, prefsLoaded, DEFAULT_ENABLED } = await import('../js/strategy-prefs.js');
const { evaluate, STRATEGIES, combine } = await import('../js/strategies.js');

test('switched-off strategies are read from the profile settings', () => {
  const s = { live_allowed: true, strategies: [{ id: 'emavwap', enabled: true }, { id: 'pattern', enabled: false }, { id: 'sr', enabled: false }] };
  assert.deepEqual(disabledFrom(s), ['pattern', 'sr']);
  assert.deepEqual(disabledFrom(null), []);
  assert.equal(prefsLoaded(), false);
  assert.deepEqual(getDisabled(), []);
  assert.deepEqual(DEFAULT_ENABLED, []);                                // no strategy installed
  assert.equal(getCallRule(), 'checklist');
  applySettings({ ...s, call_rule: 'score' });
  assert.equal(getCallRule(), 'score');
  applySettings({ ...s, call_rule: 'all' });
  assert.equal(getCallRule(), 'all');
  applySettings(s);                                                   // no rule named: back to the default checklist
  assert.equal(getCallRule(), 'checklist');
  assert.deepEqual(getDisabled(), ['pattern', 'sr']);
  assert.equal(isLiveAllowed(), true);
  assert.equal(prefsLoaded(), true);
  getDisabled().push('x');                                  // a copy: callers cannot change the stored list
  assert.deepEqual(getDisabled(), ['pattern', 'sr']);
});

test('no strategy is installed: every evaluation waits', () => {
  const cs = Array.from({ length: 120 }, (_, i) => ({ ts: i * 900000, o: 100 + i, h: 101 + i, l: 99 + i, c: 100.5 + i, v: 1000 }));
  const r = evaluate(cs, { intraday: true });
  assert.equal(r.call, 'WAIT'); assert.equal(r.confidence, 0); assert.deepEqual(r.votes, []);
  assert.deepEqual(STRATEGIES, []);
  assert.equal(combine(r, r).call, 'WAIT');
  assert.equal(evaluate([]).ok, false);
});
