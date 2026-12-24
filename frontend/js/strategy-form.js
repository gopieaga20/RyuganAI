'use strict';
/* The Chart page's strategy settings form: which fields a strategy has, and reading them back. Pure (tested). The names and limits are the
   backend's (BacktestReq in backend/cpr_backtest.py), which checks every value again when it is saved. */

const num = (key, label, min, max, step = 1) => ({ key, label, type: 'number', min, max, step });
const pick = (key, label, options) => ({ key, label, type: 'select', options });
const tick = (key, label) => ({ key, label, type: 'checkbox' });

const COMMON = [
  pick('tf', 'Signal candles', [[1, '1 minute'], [3, '3 minutes'], [5, '5 minutes']]),
  pick('stop_mode', 'Stop-loss', [['sweep', "Strategy's sweep"], ['points', 'Fixed points'], ['vwap', 'VWAP'], ['rule', "Strategy's rule"]]),
  num('stop_pts', 'Stop (points)', 1, 2000, 0.5),
  pick('target_mode', 'Target', [['none', 'None'], ['points', 'Fixed points'], ['rr', 'Reward to risk'], ['level', 'Next level'], ['sr', 'Support / resistance'],
    ['turn', 'Turn'], ['rule', "Strategy's rule"], ['cross', 'Cross'], ['reject', 'Rejection']]),
  num('target_pts', 'Target (points)', 1, 5000, 0.5),
  num('target_rr', 'Target (× risk)', 0.1, 20, 0.1),
  pick('trail_mode', 'Trailing stop', [['none', 'Off'], ['breakeven', 'Move to entry'], ['trail', 'Trail']]),
  num('trail_trigger', 'Trail after (points)', 1, 5000, 0.5),
  num('trail_gap', 'Trail gap (points)', 1, 5000, 0.5),
  num('max_trades', 'Trades a day (backtest only)', 1, 10),
  tick('swing_on', 'Only with the swing structure (higher low / lower high)'),
];

const DOC = [num('doc_near', 'Near a level (points)', 0, 500, 0.5), num('doc_swing', 'Swing size (× average candle)', 0, 20, 0.5),
  num('doc_max_stop', 'Skip if stop wider than (0: off)', 0, 5000, 0.5), tick('doc_half', 'Book half at Target 1'), tick('doc_trail', 'Trail the rest')];

const OWN = {
  cpr: [num('buffer', 'Stop beyond the sweep', 0, 200, 0.5), num('min_risk', 'Smallest stop', 0, 1000, 0.5), num('max_risk', 'Skip if stop wider than', 1, 2000, 0.5),
    num('room_min', 'Room to next level', 0, 1000, 0.5)],
  smc: [pick('smc_entry', 'Entry on', [['choch', 'Change of character'], ['all', 'Every signal'], ['ob', 'Order block']]), num('smc_buffer', 'Stop buffer', 0, 500, 0.5)],
  ema: [num('ema_buffer', 'Stop buffer', 0, 500, 0.5)],
  vwma: [num('vwma_buffer', 'Stop buffer', 0, 500, 0.5)],
  fib: [num('fib_leg', 'Smallest swing (points)', 0, 5000, 1), num('fib_buffer', 'Stop buffer', 0, 500, 0.5), tick('fib_one_side', 'One side at a time')],
};

export const fieldsFor = strategy => [...COMMON, ...(String(strategy).startsWith('doc_') ? DOC : OWN[strategy] || [])];

/** The value each field shows: the strategy's own setting, else the backend's default. */
export function fieldValue(field, settings, defaults) {
  const v = settings?.[field.key];
  return v === undefined || v === null || v === '' ? defaults?.[field.key] : v;
}

/** The settings to save: everything the strategy already had, with the form's values over it. read(key) is the control's value (boolean for a checkbox). */
export function collect(strategy, settings, read) {
  const out = { ...settings, strategy };
  delete out.name;
  for (const f of fieldsFor(strategy)) {
    const v = read(f.key);
    if (v === undefined || v === '') continue;
    if (f.type === 'checkbox') out[f.key] = !!v;
    else if (f.type === 'number' || typeof f.options[0][0] === 'number') out[f.key] = Number(v);
    else out[f.key] = v;
  }
  return out;
}
