import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { formProblem, sltpText, SLTP_DEFAULTS, tradeDrawing, contractsFor, tradeSide, isSr } from '../js/backtest-utils.js';

const OLD = { ...SLTP_DEFAULTS, buffer: 5, min_risk: 15, max_risk: 150, target_mode: 'none', room_min: 0 };   // the first rules, for the wording tests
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
  assert.equal(sltpText(OLD), 'stop beyond the sweep +5 pts (15–150 pts) · no target');
  assert.equal(sltpText({ ...OLD, stop_mode: 'points', stop_pts: 25, target_mode: 'rr', target_rr: 2, room_min: 30 }),
    'stop 25 pts · target 2R · skip if next level < 30 pts');
  assert.equal(sltpText({ ...OLD, target_mode: 'level' }), 'stop beyond the sweep +5 pts (15–150 pts) · target next level');
});

test('percent settings read as percent and convert from Nifty points at 25,000', async () => {
  const { convertDistance } = await import('../js/backtest-utils.js');
  assert.equal(sltpText({ ...OLD, unit: 'pct', buffer: 0.02, min_risk: 0.06, max_risk: 0.6, target_mode: 'points', target_pts: 0.16, room_min: 0.12 }),
    'stop beyond the sweep +0.02% (0.06–0.6%) · target 0.16% · skip if next level < 0.12%');
  assert.equal(convertDistance(150, 'pct'), 0.6);
  assert.equal(convertDistance(2, 'pct'), 0.008);
  assert.equal(convertDistance(0.12, 'pts'), 30);
});

test('trailing stop settings are described and checked', () => {
  assert.equal(sltpText({ ...OLD, trail_mode: 'breakeven', trail_trigger: 40 }), 'stop beyond the sweep +5 pts (15–150 pts) · no target · stop to entry at +40 pts');
  assert.equal(sltpText({ ...OLD, trail_mode: 'trail', trail_trigger: 40, trail_gap: 30 }), 'stop beyond the sweep +5 pts (15–150 pts) · no target · trail 30 pts behind from +40 pts');
  assert.match(formProblem({ ...base, trail_mode: 'trail', trail_gap: 0 }), /trailing distance/);
  assert.match(formProblem({ ...base, trail_mode: 'breakeven', trail_trigger: 0 }), /must start/);
});

test('rejection entry is described and checked', () => {
  assert.match(sltpText({ ...OLD, entry: 'rejection', rej_wick: 2, rej_wait: 12 }), /enter on a CPR rejection \(wick ≥ 2× body, within 12 candles\)$/);
  assert.equal(sltpText(OLD).includes('rejection'), false);
  assert.match(formProblem({ ...base, entry: 'rejection', rej_wait: 0 }), /Wait 1 to 60/);
});

test('higher low / lower high entry is described', () => {
  assert.match(sltpText({ ...OLD, entry: 'structure', rej_wait: 24 }), /enter on a higher low \/ lower high \(within 24 candles\)$/);
  assert.match(formProblem({ ...base, entry: 'structure', rej_wait: 0 }), /Wait 1 to 60/);
});

test('the strategy defaults are the live rules (backend/cpr_sweep.py)', () => {
  assert.equal(sltpText(SLTP_DEFAULTS), 'stop beyond the sweep +30 pts (40–40 pts) · target 50 pts · skip if next level < 10 pts');
});

test('lots and trades a day are checked and described', () => {
  assert.equal(formProblem({ ...base, lots: 2, lot_qty: 0, max_trades: 3 }), null);
  assert.match(formProblem({ ...base, lots: 0 }), /Lots a trade/);
  assert.match(formProblem({ ...base, lots: 1.5 }), /Lots a trade/);
  assert.match(formProblem({ ...base, lot_qty: -1 }), /Lot size/);
  assert.match(formProblem({ ...base, max_trades: 11 }), /Max trades/);
  assert.match(sltpText({ ...OLD, max_trades: 3 }), /up to 3 trades a day$/);
  assert.equal(sltpText(OLD).includes('trades a day'), false);
});

test('the candle timeframe is checked', () => {
  assert.equal(formProblem({ ...base, tf: 15 }), null);
  assert.equal(formProblem({ ...base, tf: 3 }), null);
  assert.equal(formProblem({ ...base, tf: 1 }), null);
  assert.match(formProblem({ ...base, tf: 2 }), /timeframe/);
});

test('the trade chart draws the signal, entry, stop, target, last stop and exit', () => {
  const candles = [0, 300, 600, 900, 1200].map(t => ({ t: 1000 + t }));
  const tr = { dir: 1, signal_t: 1000, entry_t: 1300, entry: 100, stop: 60, target: 150, exit_stop: 100, exit_t: 1950, points: 50, why: 'Target' };
  const d = tradeDrawing([tr], candles);
  assert.deepEqual(d.segments.map(s => [s.title, s.value, s.from, s.to]), [['Entry', 100, 1300, 1900], ['SL', 60, 1300, 1900], ['Target', 150, 1300, 1900], ['Last stop', 100, 1300, 1900]]);
  assert.deepEqual(d.markers.map(m => m.text), ['CE signal', 'Entry 100', 'Target +50 pts']);
  assert.equal(d.markers[0].shape, 'arrowUp');
  const pe = tradeDrawing([{ ...tr, dir: -1, target: null, exit_stop: 60, points: -40, why: 'SL', breakout_t: 900 }], candles);
  assert.deepEqual(pe.segments.map(s => s.title), ['Entry', 'SL']);
  assert.deepEqual(pe.markers.map(m => m.text), ['PE signal', 'Entry 100', 'SL -40 pts']);   // the breakout before the first candle is left out
  const rej = tradeDrawing([{ ...tr, signal_t: 1300, entry_t: 1600, breakout_t: 1000 }], candles);
  assert.deepEqual(rej.markers.map(m => m.text), ['Breakout', 'CE signal', 'Entry 100', 'Target +50 pts']);
});

test('the signal candle colour option is described', () => {
  assert.equal(SLTP_DEFAULTS.candle, 'any');
  assert.doesNotMatch(sltpText(SLTP_DEFAULTS), /candle red/);
  assert.match(sltpText({ ...SLTP_DEFAULTS, candle: 'match' }), /signal candle red for PE \/ green for CE/);
});

test('the VWAP strategy is described with its own entry and stop', () => {
  const t = sltpText({ ...SLTP_DEFAULTS, strategy: 'vwap', stop_mode: 'vwap', entry: 'rejection', candle: 'match' });
  assert.match(t, /stop 25 pts beyond the VWAP/);
  assert.match(t, /after a VWAP cross: higher low \+ breakout or rejection \(wick ≥ 1× body\), within 12 candles/);
  assert.doesNotMatch(t, /CPR rejection|candle red/);
  assert.match(sltpText({ ...SLTP_DEFAULTS, strategy: 'vwap', vwap_entry: 'hl' }), /higher low \+ breakout, within/);
  assert.match(sltpText(SLTP_DEFAULTS), /beyond the sweep/);
  assert.match(formProblem({ ...base, stop_mode: 'vwap' }), /VWAP stop is for the VWAP strategies/);
  assert.equal(formProblem({ ...base, strategy: 'vwap', stop_mode: 'vwap' }), null);
  assert.match(formProblem({ ...base, strategy: 'vwap', stop_mode: 'vwap', vwap_stop: 0 }), /beyond the VWAP/);
});

test('the VWAP pullback setting is described only when relaxed', () => {
  const v = { ...SLTP_DEFAULTS, strategy: 'vwap' };
  assert.doesNotMatch(sltpText(v), /may touch/);
  assert.match(sltpText({ ...v, vwap_pullback: 'any' }), /the higher low may touch the VWAP/);
});

test('the CPR + VWAP strategy uses the VWAP rules plus the CPR side', () => {
  const t = sltpText({ ...SLTP_DEFAULTS, strategy: 'cpr_vwap', stop_mode: 'vwap' });
  assert.match(t, /stop 25 pts beyond the VWAP/);
  assert.match(t, /after a VWAP cross: .* · CE only on a close above the CPR, PE below/);
  assert.match(sltpText({ ...SLTP_DEFAULTS, strategy: 'cpr_vwap', cpr_side: 'vwap' }), /the close and the VWAP above the CPR/);
  assert.equal(formProblem({ ...base, strategy: 'cpr_vwap', stop_mode: 'vwap' }), null);
});

test('the support / resistance target is described and checked', () => {
  assert.match(sltpText({ ...SLTP_DEFAULTS, target_mode: 'sr' }), /target 50 pts, or a support \/ resistance from 30 pts before it/);
  assert.match(sltpText({ ...SLTP_DEFAULTS, unit: 'pct', target_mode: 'sr', target_min: 0.12 }), /from 0.12% before it/);
  assert.match(formProblem({ ...base, target_mode: 'sr', target_min: 0 }), /least move/);
  assert.equal(formProblem({ ...base, target_mode: 'sr' }), null);
});

test('the last signal time is described and checked', () => {
  assert.doesNotMatch(sltpText(SLTP_DEFAULTS), /no new trades/);
  assert.match(sltpText({ ...SLTP_DEFAULTS, last_signal: '13:00' }), /no new trades after 13:00/);
  assert.match(formProblem({ ...base, last_signal: '15:00' }), /09:30 to 14:30/);
  assert.equal(formProblem({ ...base, last_signal: '13:00' }), null);
  for (const strategy of ['fib', 'ema', 'vwma', 'smc', 'liq']) {          // built on candles: 15:00 is allowed
    assert.equal(formProblem({ ...base, strategy, last_signal: '15:00' }), null);
    assert.match(formProblem({ ...base, strategy, last_signal: '15:05' }), /09:30 to 15:00/);
  }
});

test('the top 3 sectors check is described', () => {
  assert.doesNotMatch(sltpText(SLTP_DEFAULTS), /sectors/);
  assert.match(sltpText({ ...SLTP_DEFAULTS, sectors: 'all' }), /sectors Financials, IT, Energy all with the trade since the open/);
  assert.match(sltpText({ ...SLTP_DEFAULTS, sectors: 'two' }), /all but one with the trade/);
});

test('the chosen sectors are named and at least one is needed', () => {
  assert.match(sltpText({ ...SLTP_DEFAULTS, sectors: 'all', sector_list: ['Financials', 'Auto'] }), /sectors Financials, Auto all with the trade/);
  assert.match(formProblem({ ...base, sectors: 'all', sector_list: [] }), /at least one sector/);
  assert.equal(formProblem({ ...base, sectors: 'off', sector_list: [] }), null);
});

test('the VWAP early cross is described and checked', () => {
  const t = sltpText({ ...SLTP_DEFAULTS, strategy: 'vwap_early', stop_mode: 'vwap' });
  assert.match(t, /stop 25 pts beyond the VWAP/);
  assert.match(t, /enter on the VWAP cross candle \(close ≥ 15 pts beyond, body ≥ half the range, ≤ 2 crosses in 12 candles, VWAP moved ≥ 8 pts in 12 candles from 10:00\) · an opposite cross exits and reverses/);
  assert.doesNotMatch(sltpText({ ...SLTP_DEFAULTS, strategy: 'vwap_early', early_flat: 0, early_reverse: 'off' }), /VWAP moved|reverses/);
  assert.equal(formProblem({ ...base, strategy: 'vwap_early', stop_mode: 'vwap' }), null);
  assert.match(formProblem({ ...base, strategy: 'vwap_early', early_chop: 0 }), /Max VWAP crosses/);
});

test('the CPR + VWAP + no late entry is described and checked', () => {
  const v = { ...SLTP_DEFAULTS, strategy: 'cpr_vwap_late', stop_mode: 'vwap' };
  assert.match(sltpText(v), /after a VWAP cross: .* · CE only on a close above the CPR, PE below · no entry if the signal candle already closed 40 pts\+ beyond the cross candle's close/);
  assert.match(sltpText({ ...v, unit: 'pct', late_move: 0.16 }), /already closed 0.16%\+ beyond/);
  assert.doesNotMatch(sltpText({ ...v, strategy: 'cpr_vwap' }), /no entry if/);
  assert.equal(formProblem({ ...base, strategy: 'cpr_vwap_late', stop_mode: 'vwap' }), null);
  assert.match(formProblem({ ...base, strategy: 'cpr_vwap_late', late_move: 0 }), /late-entry distance/);
});

test('1 and 3 minute candles are allowed only for the days Angel keeps', () => {
  assert.equal(formProblem({ ...base, tf: 1, start: '2026-11-10', end: '2026-12-01' }), null);        // 25 days back (today is 5 Dec)
  assert.equal(formProblem({ ...base, tf: 3, start: '2026-11-10', end: '2026-12-01' }), null);
  assert.match(formProblem({ ...base, tf: 1, start: '2026-02-01', end: '2026-12-01' }), /only about 210 days of 1-minute candles/);
  assert.equal(formProblem({ ...base, tf: 3, start: '2026-02-01', end: '2026-12-01' }), null);          // 3 minutes goes back about 18 months
  assert.match(formProblem({ ...base, tf: 3, start: '2024-01-01', end: '2026-12-01' }), /only about 540 days of 3-minute/);
  assert.equal(formProblem({ ...base, tf: 5, start: '2026-02-01', end: '2026-12-01' }), null);         // 5 minutes goes much further back
  assert.match(formProblem({ ...base, tf: 2 }), /Pick a candle timeframe/);
});

test('the CPR + VWAP + entry & hammer rules are described and checked', () => {
  const v = { ...SLTP_DEFAULTS, strategy: 'cpr_vwap_rules', stop_mode: 'vwap' };
  const t = sltpText(v);
  assert.match(t, /CE only on a close above the CPR, PE below/);
  assert.match(t, /first candle of the day moved 50 pts\+ \(green above the VWAP \/ red below it\)/);
  assert.match(t, /a signal candle that moved 30 pts\+ \(high to low\) is entered at the next candle/);
  assert.match(t, /enter when price breaks the signal candle's high \(CE\) \/ low \(PE\) within 3 candles/);
  assert.match(t, /stop at the low \/ high of a strong hammer \/ inverted hammer signal candle \(tail ≥ 2× body\)/);
  const off = sltpText({ ...v, rules_move: 0, rules_early: 0, rules_break: 0, rules_hammer: 0 });
  assert.doesNotMatch(off, /first candle of the day|entered at the next candle|breaks the signal|hammer/);
  assert.match(sltpText({ ...v, unit: 'pct', rules_move: 0.1 }), /first candle of the day moved 0.1%\+/);
  assert.equal(formProblem({ ...base, strategy: 'cpr_vwap_rules', stop_mode: 'vwap' }), null);
  assert.match(formProblem({ ...base, strategy: 'cpr_vwap_rules', rules_move: -1 }), /0 or more/);
  assert.match(formProblem({ ...base, strategy: 'cpr_vwap_rules', rules_break: 1.5 }), /Rule 3/);
  assert.equal(formProblem({ ...base, strategy: 'cpr_vwap_rules', rules_move: 0, rules_early: 0, rules_break: 0, rules_hammer: 0 }), null);
});

test('the page opens on 5-minute candles (the strategy), not on the first option', () => {
  const html = readFileSync(new URL('../index.html', import.meta.url), 'utf8');
  const sel = html.match(/<select id="cbt-tf">([\s\S]*?)<\/select>/)[1];
  assert.match(sel, /<option value="5" selected>/);
  assert.equal((sel.match(/ selected/g) || []).length, 1);
});

test('each CPR + VWAP rule has a switch that hides it from the description', () => {
  const v = { ...SLTP_DEFAULTS, strategy: 'cpr_vwap_rules', stop_mode: 'vwap' };
  assert.equal(v.rules_move_on && v.rules_early_on && v.rules_break_on && v.rules_hammer_on, true);       // all on by default
  assert.doesNotMatch(sltpText({ ...v, rules_move_on: false }), /first candle of the day/);
  assert.match(sltpText({ ...v, rules_move_on: false }), /entered at the next candle/);
  assert.doesNotMatch(sltpText({ ...v, rules_early_on: false }), /entered at the next candle/);
  assert.doesNotMatch(sltpText({ ...v, rules_break_on: false }), /breaks the signal/);
  assert.doesNotMatch(sltpText({ ...v, rules_hammer_on: false }), /hammer/);
  assert.doesNotMatch(sltpText({ ...v, rules_move_on: false, rules_early_on: false, rules_break_on: false, rules_hammer_on: false }), /first candle of the day|entered at the next candle|breaks the signal|hammer/);
});

test('the simple VWAP breakout says its entry and CPR side rule', () => {
  const p = { ...base, strategy: 'vwap_simple', stop_mode: 'vwap' };
  assert.equal(formProblem(p), null);
  assert.match(formProblem({ ...p, simple_gap: -1 }), /CPR top/);
  assert.match(sltpText(p), /closes across the VWAP.*within 12 candles.*more than 50 pts above the CPR top: CE only/);
  assert.doesNotMatch(sltpText({ ...p, simple_gap: 0 }), /CE only/);
});

test('entry rules A and B are described and checked only when ticked', () => {
  assert.doesNotMatch(sltpText(base), /of R2|before 12:00/);
  const p = { ...base, r2_on: true, flat_on: true };
  assert.equal(formProblem(p), null);
  assert.match(sltpText(p), /within 25 pts of R2.*day's high \/ low 15 pts\+ ahead.*under 5 pts/);
  assert.match(formProblem({ ...p, r2_pts: -1 }), /rule A/);
  assert.match(formProblem({ ...p, flat_move: -1 }), /rule B/);
});

test('the A & B strategy always describes both rules', () => {
  const p = { ...base, strategy: 'cpr_vwap_ab', stop_mode: 'vwap', r2_on: false, flat_on: false };
  assert.equal(formProblem(p), null);
  assert.match(sltpText(p), /of R2 \(CE\).*before 12:00 no entry/);
  assert.match(formProblem({ ...p, r2_pts: -1 }), /rule A/);
});

test('the option chain tab picks the contracts of one strike', () => {
  const rows = [{ strike: 100, ce: { symbol: 'X100CE' }, pe: { symbol: 'X100PE' } }, { strike: 110, ce: { symbol: 'X110CE' } }];
  assert.deepEqual(contractsFor(rows, 100, 'CE'), ['X100CE']);
  assert.deepEqual(contractsFor(rows, 100, 'both'), ['X100CE', 'X100PE']);
  assert.deepEqual(contractsFor(rows, 110, 'PE'), []);
  assert.deepEqual(contractsFor([], 100, 'CE'), []);
});

test('a buy on a put\'s own chart is labelled PE', () => {
  assert.equal(tradeSide({ dir: 1, side: 'PE' }), 'PE');
  assert.equal(tradeSide({ dir: -1 }), 'PE');
  assert.equal(tradeSide({ dir: 1 }), 'CE');
});

test('a trendline trade draws its line on to the signal candle', () => {
  const candles = [1, 2, 3, 4, 5].map(i => ({ t: i * 300 }));
  const d = tradeDrawing([{ dir: 1, line: [300, 110, 900, 106], signal_t: 1500, entry_t: 1500, entry: 107, stop: 60, exit_t: 1500, points: 1, why: 'x' }], candles);
  assert.deepEqual(d.trendlines[0].map(p => p.value), [110, 108, 106, 104, 102]);
});

test('option day high / low exits are described, and draw no underlying stop line', () => {
  assert.match(sltpText({ ...SLTP_DEFAULTS, strategy: 'vwap_simple', stop_mode: 'day', target_mode: 'day', trail_mode: 'none' }), /option.s day low.*its day high/);
  const candles = [0, 300, 600].map(t => ({ t: 1000 + t }));
  const d = tradeDrawing([{ dir: 1, signal_t: 1000, entry_t: 1300, entry: 100, stop: null, target: null, exit_stop: null, exit_t: 1600, points: 5, why: '15:15' }], candles);
  assert.deepEqual(d.segments.map(s => s.title), ['Entry']);
});

test('VWAP + support / resistance: its own words, time limit and VWAP stop', async () => {
  const u = await import('../js/backtest-utils.js');
  const p = { ...u.SLTP_DEFAULTS, ...u.SR_SETTINGS, strategy: 'vwap_sr', symbols: ['NIFTY 50'], start: '2026-12-01', end: '2026-12-08', today: new Date('2026-12-08') };
  assert.equal(u.formProblem(p), null);
  assert.match(u.formProblem({ ...p, strategy: 'cpr', stop_mode: 'sweep' }), /09:30 to 14:30/);
  assert.equal(u.formProblem({ ...p, stop_mode: 'vwap' }), null);
  assert.equal(u.sltpText(p), "Rule 1 and Rule 2 · skip when price was rejected 20–30 pts ahead · the rule's stop · target 100 pts, or a 15-minute support / resistance from 20 pts before it · one CE and one PE a day · no new trades after 15:00");
  assert.match(u.sltpText({ ...p, sr_rules: '2', target_mode: 'none' }), /^Rule 2 only .* no target/);
});

test('the CPR-checked version behaves like VWAP + S/R and says what it skips', async () => {
  const u = await import('../js/backtest-utils.js');
  const p = { ...u.SLTP_DEFAULTS, ...u.SR_SETTINGS, strategy: 'vwap_sr_cpr', symbols: ['NIFTY 50'], start: '2026-12-01', end: '2026-12-08', today: new Date('2026-12-08'), tf: 1 };
  assert.equal(u.formProblem(p), null);
  assert.match(u.sltpText(p), /skip when the CPR is within 30 pts ahead/);
  assert.equal(u.liveProblem(p), null);
});

test('VWAP + S/R skips an earlier rejection 20 to 30 points ahead unless turned off', async () => {
  const u = await import('../js/backtest-utils.js');
  const p = { ...u.SLTP_DEFAULTS, ...u.SR_SETTINGS, strategy: 'vwap_sr' };
  assert.match(u.sltpText(p), /rejected 20–30 pts ahead/);
  assert.doesNotMatch(u.sltpText({ ...p, sr_skip: 0 }), /rejected/);
});

test('target rules: VWAP + S/R uses its own fixed points and level distance; any strategy can use 15-minute turning levels', () => {
  const sr = sltpText({ ...SLTP_DEFAULTS, strategy: 'vwap_sr', stop_mode: 'rule', target_mode: 'rule', sr_fixed: 150, sr_room: 30, max_trades: 2 });
  assert.match(sr, /target 150 pts, or a 15-minute support \/ resistance from 30 pts before it/);
  const turn = sltpText({ ...SLTP_DEFAULTS, strategy: 'cpr', target_mode: 'turn', target_pts: 60, target_min: 15 });
  assert.match(turn, /target 60 pts, or a 15-minute support \/ resistance from 15 pts before it/);
  assert.match(formProblem({ ...base, strategy: 'cpr', target_mode: 'turn', target_pts: 0 }) || '', /target must be more than 0/);
});

test('the stock strategy is a VWAP + S/R one with its own words', () => {
  assert.equal(isSr('vwap_sr_stock'), true);
  const t = sltpText({ ...SLTP_DEFAULTS, strategy: 'vwap_sr_stock', stop_mode: 'rule', target_mode: 'rule', sr_floor: 0.4, sr_target_r: 1.5, max_trades: 2 });
  assert.match(t, /Rule 1 only \(for stocks\) · stop at least 0.4% of the price · target a 15-minute support \/ resistance between 1× and 1.5× the stop, else 1.5× the stop/);
});
