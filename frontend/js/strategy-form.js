'use strict';
/* The Chart page's strategy settings form: which fields a strategy has, and reading them back. Pure (tested). The names and limits are the
   backend's (BacktestReq in backend/cpr_backtest.py), which checks every value again when it is saved. */

import { DISTANCE_KEYS, convertDistance } from './backtest-utils.js';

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

const MINE = [
  pick('tf', 'Signal candles', [[1, '1 minute'], [3, '3 minutes'], [5, '5 minutes'], [15, '15 minutes'], [60, '1 hour']]),
  pick('stop_mode', 'Stop-loss', [['rule', "Strategy's rule"], ['points', 'Fixed points']]),
  num('stop_pts', 'Stop (points)', 1, 2000, 0.5),
  pick('target_mode', 'Target', [['rule', 'R1 / R2 (S1 / S2)'], ['points', 'Fixed points'], ['lock', 'Fixed points + R1 / R2 (reversal exit)']]),
  num('target_pts', 'Target (points)', 1, 5000, 0.5),
  tick('own_half', 'Half at R1 / S1, the rest to R2 / S2'),
  tick('own_trail', 'Trailing stop-loss'),
  num('own_max_away', 'Skip if farther from CPR / VWAP than (points, 0 = off)', 0, 5000, 0.5),
  tick('own_retest', 'Wait for retracement'),
  tick('own_skip_shapes', 'Skip a doji, hammer or inverted hammer signal candle'),
  tick('own_break', 'Enter when the signal candle high / low is crossed'),
  num('own_vol', 'Breakout volume at least (× the 20-candle average, 0 = off)', 0, 20, 0.1),
  num('own_buffer', 'Breakout buffer (% of price)', 0, 5, 0.05),
  tick('own_inside', 'Also enter when price comes back inside the first candle, across VWAP'),
  tick('own_reverse', 'Also enter on a reversal from S1 / S2 (CE) or R1 / R2 (PE)'),
  tick('own_body', 'Signal candle: green, open and close above VWAP (CE); red, below (PE)'),
  tick('own_colour', 'Skip a red signal candle for CE, a green one for PE'),
  num('own_sr_near', 'Skip if earlier resistance (CE) / support (PE) is within (points, 0 = off)', 0, 5000, 0.5),
  tick('own_pa_entry', 'Price action entry candle'),
  tick('own_pa_exit', 'Exit on an opposite engulfing candle'),
];

export const fieldsFor = strategy => String(strategy).startsWith('r_') ? MINE.filter(f => (strategy !== 'r_smc' || f.key !== 'own_trail') && (strategy === 'r_cpr' || !['own_skip_shapes', 'own_max_away'].includes(f.key)) && (['r_cpr', 'r_pivot'].includes(strategy) || (strategy === 'r_orbx' && f.key === 'own_retest') || !['own_retest', 'own_break'].includes(f.key)) && (strategy === 'r_orb' ? f.key !== 'own_pa_entry' : !['own_vol', 'own_colour', 'own_sr_near'].includes(f.key)))
  .filter(f => strategy === 'r_pivot' || f.key !== 'own_body')
  .filter(f => strategy === 'r_cprorb' || f.key !== 'own_reverse')
  .filter(f => strategy === 'r_orbx' || !['own_buffer', 'own_inside'].includes(f.key))
  .map(f => f.key === 'target_mode' && !['r_cpr', 'r_pivot', 'r_orb', 'r_cprorb', 'r_levels', 'r_orbx'].includes(strategy) ? { ...f, options: f.options.filter(o => o[0] !== 'lock') } : f) : [...COMMON, ...(String(strategy).startsWith('doc_') ? DOC : OWN[strategy] || [])];

export const UNITS = [['pct', '% of price (any symbol)'], ['pts', 'Nifty points (scaled for other symbols)']];
const OWN_UNIT = [['own', 'Points of the symbol (set on the Backtest page)']];          // converting these needs a symbol's price
/** A setting saved without a unit is in Nifty points, as the backend reads it. */
export const unitOf = settings => (['pct', 'own'].includes(settings?.unit) ? settings.unit : 'pts');

/** The field's label in a unit: only distances change. */
export function labelFor(field, unit) {
  if (!DISTANCE_KEYS.includes(field.key)) return field.label;
  const word = unit === 'pct' ? '% of price' : unit === 'own' ? 'points' : 'Nifty points';
  return field.label.includes('points') ? field.label.replace('points', word) : `${field.label} (${word})`;
}

/** The same settings with every distance in `unit`. defaults: the backend's (in points), for the distances the settings leave out. */
export function toUnit(settings, unit, defaults = {}) {
  if (unitOf(settings) === unit || unit === 'own' || unitOf(settings) === 'own') return { ...settings, unit: unitOf(settings) };
  const out = { ...settings, unit };
  for (const k of DISTANCE_KEYS) {
    const v = settings[k] ?? (defaults[k] === undefined ? undefined : unitOf(settings) === 'pct' ? convertDistance(defaults[k], 'pct') : defaults[k]);
    if (v !== undefined && v !== '') out[k] = convertDistance(Number(v), unit);
  }
  return out;
}

/** The form's HTML: the unit first, then the strategy's fields, ids `<prefix>-<key>`. esc escapes text. */
export function formHtml(settings, defaults, prefix, esc) {
  const unit = unitOf(settings);
  const select = (id, options, v) => `<select id="${id}">${options.map(([val, text]) => `<option value="${val}"${String(val) === String(v) ? ' selected' : ''}>${esc(text)}</option>`).join('')}</select>`;
  const wrap = (id, label, control) => `<div class="fg"><label for="${id}">${esc(label)}</label>${control}</div>`;
  return wrap(`${prefix}-unit`, 'Distances in', select(`${prefix}-unit`, unit === 'own' ? OWN_UNIT : UNITS, unit)) + fieldsFor(settings.strategy).map(f => {
    const distance = DISTANCE_KEYS.includes(f.key), id = `${prefix}-${f.key}`;
    let v = fieldValue(f, settings, defaults);
    if (distance && unit === 'pct' && (settings[f.key] ?? '') === '' && v !== undefined) v = convertDistance(Number(v), 'pct');      // a default, in points
    if (f.type === 'checkbox') return `<label class="ch-set-check"><input type="checkbox" id="${id}"${v ? ' checked' : ''}> ${esc(f.label)}</label>`;
    const control = f.type === 'select' ? select(id, f.options, v)
      : `<input type="number" id="${id}" min="${distance && unit !== 'pts' ? 0 : f.min}" max="${f.max}" step="any" value="${v ?? ''}">`;
    return wrap(id, labelFor(f, unit), control);
  }).join('');
}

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
