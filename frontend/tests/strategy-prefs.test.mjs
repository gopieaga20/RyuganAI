import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.window = { location: { protocol: 'http:' } };
const { disabledFrom, applySettings, getDisabled, getCallRule, isLiveAllowed, prefsLoaded, DEFAULT_ENABLED } = await import('../js/strategy-prefs.js');
const { evaluate, STRATEGIES } = await import('../js/strategies.js');

test('switched-off strategies are read from the profile settings', () => {
  const s = { live_allowed: true, strategies: [{ id: 'emavwap', enabled: true }, { id: 'pattern', enabled: false }, { id: 'sr', enabled: false }] };
  assert.deepEqual(disabledFrom(s), ['pattern', 'sr']);
  assert.deepEqual(disabledFrom(null), []);
  assert.equal(prefsLoaded(), false);
  assert.deepEqual(getDisabled(), []);                                  // the defaults until the server answers: all six on
  assert.deepEqual(DEFAULT_ENABLED, ['emavwap', 'rsi', 'sr', 'pohlc', 'trendline', 'pattern', 'pcr']);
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

function candles(n = 120) {
  let seed = 7;
  const rnd = () => (seed = seed * 16807 % 2147483647) / 2147483647;
  const out = []; let p = 100;
  for (let i = 0; i < n; i++) { const o = p; p += 0.3 + (rnd() - 0.5) * 0.8; out.push({ ts: 1767584100000 + i * 900000, o, h: Math.max(o, p) + 0.2, l: Math.min(o, p) - 0.2, c: p, v: 1000 }); }
  return out;
}

test('a disabled strategy casts no vote and the maximum score shrinks', () => {
  const c = candles(), all = evaluate(c), part = evaluate(c, { disable: ['pattern', 'sr'] });
  assert.ok(!part.votes.some(v => v.id === 'pattern' || v.id === 'sr'));
  assert.equal(part.maxScore, all.maxScore - 2);
});

test('with every strategy off the answer is WAIT, not NaN', () => {
  const r = evaluate(candles(), { disable: STRATEGIES.map(s => s.id) });
  assert.equal(r.call, 'WAIT'); assert.equal(r.confidence, 0); assert.equal(r.maxScore, 0);
  assert.match(r.reason, /switched on/);
});

test("call rule 'all': a call needs every switched-on part to agree", () => {
  const c = candles(), off = ['sr', 'pattern'];
  for (let e = 60; e < c.length; e++) {
    const r = evaluate(c.slice(0, e + 1), { disable: off, callRule: 'all' });
    assert.ok(r.votes.every(v => !off.includes(v.id)));
    const voters = r.votes.map(v => v.vote);
    if (r.call === 'BUY CE') { assert.ok(voters.every(x => x === 1)); assert.equal(r.confidence, 95); }
    if (r.call === 'BUY PE') { assert.ok(voters.every(x => x === -1)); assert.equal(r.confidence, 95); }
    if (r.call === 'WAIT' && r.adx >= 20 && r.maxScore > 0) assert.ok(!voters.every(x => x === 1) && !voters.every(x => x === -1));
  }
});
