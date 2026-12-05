import test from 'node:test';
import assert from 'node:assert/strict';
import { formProblem, sltpText, SLTP_DEFAULTS } from '../js/backtest-utils.js';

const base = { symbols: ['NIFTY 50'], start: '2026-09-01', end: '2026-12-01', today: new Date('2026-12-05'), ...SLTP_DEFAULTS };

test('stop and target settings are checked before a run', () => {
  assert.equal(formProblem(base), null);
  assert.match(formProblem({ ...base, min_risk: 200 }), /least stop/);
  assert.match(formProblem({ ...base, stop_mode: 'points', stop_pts: 0 }), /stop must be/);
  assert.match(formProblem({ ...base, target_mode: 'points', target_pts: 0 }), /target must be/);
  assert.match(formProblem({ ...base, target_mode: 'rr', target_rr: 0 }), /multiple/);
  assert.equal(formProblem({ ...base, stop_mode: 'points', min_risk: 500 }), null);   // sweep limits do not matter for a fixed stop
});

test('the run header says which stop and target were used', () => {
  assert.equal(sltpText(SLTP_DEFAULTS), 'stop beyond the sweep +5 pts (15–150 pts) · no target');
  assert.equal(sltpText({ ...SLTP_DEFAULTS, stop_mode: 'points', stop_pts: 25, target_mode: 'rr', target_rr: 2, room_min: 30 }),
    'stop 25 pts · target 2R · skip if next level < 30 pts');
  assert.equal(sltpText({ ...SLTP_DEFAULTS, target_mode: 'level' }), 'stop beyond the sweep +5 pts (15–150 pts) · target next level');
});

test('percent settings read as percent and convert from Nifty points at 25,000', async () => {
  const { convertDistance } = await import('../js/backtest-utils.js');
  assert.equal(sltpText({ ...SLTP_DEFAULTS, unit: 'pct', buffer: 0.02, min_risk: 0.06, max_risk: 0.6, target_mode: 'points', target_pts: 0.16, room_min: 0.12 }),
    'stop beyond the sweep +0.02% (0.06–0.6%) · target 0.16% · skip if next level < 0.12%');
  assert.equal(convertDistance(150, 'pct'), 0.6);
  assert.equal(convertDistance(2, 'pct'), 0.008);
  assert.equal(convertDistance(0.12, 'pts'), 30);
});

test('trailing stop settings are described and checked', () => {
  assert.equal(sltpText({ ...SLTP_DEFAULTS, trail_mode: 'breakeven', trail_trigger: 40 }), 'stop beyond the sweep +5 pts (15–150 pts) · no target · stop to entry at +40 pts');
  assert.equal(sltpText({ ...SLTP_DEFAULTS, trail_mode: 'trail', trail_trigger: 40, trail_gap: 30 }), 'stop beyond the sweep +5 pts (15–150 pts) · no target · trail 30 pts behind from +40 pts');
  assert.match(formProblem({ ...base, trail_mode: 'trail', trail_gap: 0 }), /trailing distance/);
  assert.match(formProblem({ ...base, trail_mode: 'breakeven', trail_trigger: 0 }), /must start/);
});

test('rejection entry is described and checked', () => {
  assert.match(sltpText({ ...SLTP_DEFAULTS, entry: 'rejection', rej_wick: 2, rej_wait: 12 }), /enter on a CPR rejection \(wick ≥ 2× body, within 12 candles\)$/);
  assert.equal(sltpText(SLTP_DEFAULTS).includes('rejection'), false);
  assert.match(formProblem({ ...base, entry: 'rejection', rej_wait: 0 }), /Wait 1 to 60/);
});

test('higher low / lower high entry is described', () => {
  assert.match(sltpText({ ...SLTP_DEFAULTS, entry: 'structure', rej_wait: 24 }), /enter on a higher low \/ lower high \(within 24 candles\)$/);
  assert.match(formProblem({ ...base, entry: 'structure', rej_wait: 0 }), /Wait 1 to 60/);
});
