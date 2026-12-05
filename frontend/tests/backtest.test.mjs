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
  assert.equal(sltpText(SLTP_DEFAULTS), 'stop beyond the sweep +5 (15–150 pts) · no target');
  assert.equal(sltpText({ ...SLTP_DEFAULTS, stop_mode: 'points', stop_pts: 25, target_mode: 'rr', target_rr: 2, room_min: 30 }),
    'stop 25 pts · target 2R · skip if next level < 30 pts');
  assert.equal(sltpText({ ...SLTP_DEFAULTS, target_mode: 'level' }), 'stop beyond the sweep +5 (15–150 pts) · target next level');
});
