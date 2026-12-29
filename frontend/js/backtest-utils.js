'use strict';
/* Pure helpers for the Backtest page (no DOM, so node tests can import them). */
const iso = d => d.toISOString().slice(0, 10);

/** The live rules (backend/cpr_sweep.py, from 5 Dec 2026): keep in step with BUFFER, MIN_RISK, MAX_RISK, TARGET_PTS and ROOM_MIN there. */
/** S8's own settings (backend/chandelier.py). */
export const CE_SETTINGS = { ce_atr: 22, ce_mult: 3, ce_close: true, ce_htf: false, ce_htf_tf: 240, ce_htf_len: 63, ce_adx: false, ce_adx_min: 20, ce_adx_len: 14, ce_filter: 'none', ce_filter_len: 20, ce_stop: 'atr', ce_sl: 1, ce_tp1: 1, ce_tp2: 2, ce_tp3: 3, ce_book: 'half', ce_be: true, ce_flip: true, ce_wm: false, ce_wm_tol: 0.75, ce_wm_height: 1, ce_wm_wait: 15, ce_wm_recent: 10, ce_wide: 0, ce_conf: false, ce_conf_pct: 50, ce_conf_at: 'line', ce_conf_wait: 5, ce_near: false, ce_near_atr: 0.25, ce_near_by: 'clear', ce_near_wait: 10 };
export const SLTP_DEFAULTS = { ...CE_SETTINGS, own_inside: true, own_buffer: 0.2, own_reverse: true, own_body: true, own_colour: true, own_sr_near: 30, own_vol: 1.5, own_break: true, own_skip_shapes: true, own_max_away: 50, own_retest: true, own_pa_entry: true, own_pa_exit: true, own_trail: false, own_half: true, unit: 'pts', stop_mode: 'sweep', buffer: 30, min_risk: 40, max_risk: 40, stop_pts: 30, target_mode: 'points', target_pts: 50, target_rr: 2, target_min: 30, room_min: 10, trail_mode: 'none', trail_trigger: 40, trail_gap: 30, entry: 'signal', rej_wick: 1, rej_wait: 12, max_trades: 1, candle: 'any', vwap_entry: 'either', vwap_stop: 25, vwap_pullback: 'beyond', cpr_side: 'close', last_signal: '14:30', sectors: 'off', early_cross: 15, early_chop: 2, early_flat: 8, early_reverse: 'on', late_move: 40, rules_move: 50, rules_early: 30, rules_break: 3, rules_hammer: 2, rules_move_on: true, rules_early_on: true, rules_break_on: true, rules_hammer_on: true, near_on: false, swing_on: false, near_pts: 20, first_entry: '09:30', simple_gap: 50, r2_on: false, r2_pts: 25, flat_on: false, flat_near: 15, flat_move: 5, trend_swing: 2, sr_rules: 'both', sr_skip: 30, sr_room: 20, sr_fixed: 100, sr_floor: 0.3, sr_target_r: 2, smc_entry: 'choch', smc_buffer: 5, reject_on: false, reject_near: 10, liq_entry: 'either', liq_gap: 3, liq_buffer: 5, liq_wait: 12, liq_mss: true, liq_vwap: false, liq_gap_open: false, vwma_buffer: 10, fib_leg: 80, fib_buffer: 10, fib_near_on: false, swing_on: false, fib_near: 10, fib_one_side: true, doc_sd: 2, doc_swing: 3, doc_trail: false, doc_half: true, doc_flip: '', doc_max_stop: 0, doc_near: 10 };
/** "Strategy on the option's chart" (Option chain tab): the distances are option premium points, so the Stocks tab's numbers do not carry over. */
export const CHART_DISTANCES = { unit: 'pts', stop_mode: 'points', stop_pts: 20, target_mode: 'points', target_pts: 30, target_min: 20, room_min: 0, buffer: 5, min_risk: 5, max_risk: 60, trail_trigger: 20, trail_gap: 15, vwap_stop: 10, early_cross: 5, early_flat: 3, late_move: 20, rules_move: 20, rules_early: 15, near_pts: 10, simple_gap: 20, r2_pts: 10, flat_near: 8, flat_move: 2, smc_buffer: 2, reject_near: 4, liq_gap: 1, liq_buffer: 2, ema_buffer: 0.5, vwma_buffer: 3, fib_leg: 20, fib_buffer: 3, sectors: 'off' };
/** The option symbols of one chain row: side "CE", "PE" or "both". */
export function contractsFor(rows, strike, side) {
  const row = (rows || []).find(r => r.strike === strike);
  return (side === 'both' ? ['ce', 'pe'] : [String(side).toLowerCase()]).map(k => row?.[k]?.symbol).filter(Boolean);
}
/** "CE" or "PE": what was bought (on an option's own chart every trade is a buy, so the contract says which). */
/** The calendar date in India of a moment (ms), as a date input wants it. */
export const istDate = ms => new Date(ms + 19800000).toISOString().slice(0, 10);
/** "Candles tested up to 11 Dec 13:15: no trade on 11 Dec. " (dataTo: seconds of the newest candle tested). */
export function coverText(dataTo, trades) {
  if (!dataTo) return '';
  const ist = new Date(dataTo * 1000 + 19800000), day = ist.toISOString().slice(0, 10);
  const name = `${ist.getUTCDate()} ${['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][ist.getUTCMonth()]}`;
  const n = (trades || []).filter(t => t.day === day).length;
  return `Candles tested up to ${name} ${ist.toISOString().slice(11, 16)}: ${n ? `${n} trade${n > 1 ? 's' : ''}` : 'no trade'} on ${name}. `;
}
/** EMA 9 + VWMA 20 on an index uses its future's volume, which starts only about three months back: say so when it is later than the start asked for. */
export function volumeText(volumeFrom, start) {
  return Object.entries(volumeFrom || {}).filter(([, from]) => !from || from > start)
    .map(([sym, from]) => from ? `${sym}: no trades before ${from}, the first day its future has volume. ` : `${sym}: no volume for it, so no VWMA and no trades. `).join('');
}
export const tradeSide = t => t.side || (t.dir > 0 ? 'CE' : 'PE');
/** Days of 1 / 3-minute candles Angel serves (keep in step with FINE_DAYS in backend/cpr_backtest.py). */
export const FINE_DAYS = { 1: 210, 3: 540 };
/** VWAP + support / resistance, with or without the CPR check (backend/vwap_sr.py STRATEGIES). */
/** The twelve strategies of the owner's strategy sheet (backend/doc_strategies.py). */
export const DOC_NAMES = {
  doc_gap_ce: '1. PDHLC gap-down reversal (CE)',
  doc_gap_pe: '2. PDHLC gap-up reversal (PE)',
  doc_pivot_pe: '13. Gap-up pivot fade (PE)',
  doc_fibpb_ce: '3. Trend Fib pullback (CE)',
  doc_fibpb_pe: '4. Trend Fib pullback (PE)',
  doc_failfib_pe: '5. Failed Fib bounce (PE)',
  doc_failfib_ce: '6. Failed Fib bounce (CE)',
  doc_e9v_ce: '7. EMA 9 + VWAP retest (CE)',
  doc_e9v_pe: '8. EMA 9 + VWAP retest (PE)',
  doc_band_ce: '9. VWAP band breakout (CE)',
  doc_band_pe: '10. VWAP band breakdown (PE)',
  doc_brej_pe: '11. VWAP upper band rejection (PE)',
  doc_brej_ce: '12. VWAP lower band rejection (CE)',
};
export const isDoc = s => Object.hasOwn(DOC_NAMES, s);
export const DOC_SETTINGS = { stop_mode: 'rule', target_mode: 'rule', max_trades: 3, room_min: 0, trail_mode: 'none', last_signal: '14:30', sectors: 'off', reject_on: false, r2_on: false, flat_on: false, near_on: false, swing_on: false, doc_half: true, doc_flip: '', doc_max_stop: 0, doc_near: 10 };
const DOC_TEXT = {
  pivot: 'gap up above the pivot, a candle closes below the pivot and VWAP (by 11:00), entry when the next candle breaks its low · stop above that candle · exit at S1',
  gap: 'gap from yesterday\'s close, past its low (CE) / high (PE) and back, retest, cross of yesterday\'s close · exit at yesterday\'s open, else the far high / low',
  fibpb: 'trend-based Fib: a pullback to 0.618, a close back beyond it, then one more candle the same way · one trade a swing, then the recent swing · exit at the swing end',
  failfib: 'trend-based Fib: 0.618 fails to hold, then a second Fib over that move: a bounce to its 0.618, a close back past it and one more candle · one trade a swing, then the recent swing · stop at its 0.5 · exit at its swing end',
  e9v: '9 EMA crosses the VWAP, a close past the pullback candle, then another past that one · stop at the crossover candle · exit on a candle wholly past the 9 EMA',
  band: 'close across VWAP, a pullback, a close past the pullback candle and the VWAP band · stop at the pullback · exit at the first of yesterday\'s targets',
  brej: 'close back inside the VWAP band · stop beyond the crossover candle · exit at VWAP',
};
/** The strategy sheet's conditions that can be switched, per kind: [id, section, label, not switchable]. The same ids as CONDITIONS in backend/doc_strategies.py. */
const locked = label => ['', 'entry', label, true];
const RUN = ['run', 'stop', 'After Target 1, let half run to Target 2 (stop moves to entry)'];
const STOP_CLOSE = ['close', 'stop', 'Stop only when a candle closes beyond it (off, or a fixed-points stop: on a touch)'];
export const DOC_CONDITIONS = {
  pivot: () => [locked('Opens above the pivot; a candle closing 09:20-11:00 is below the pivot, and the next one breaks its low'), ['gap', 'entry', 'The open is also a gap up from yesterday\'s close'],
    ['vwap', 'entry', 'That close is below VWAP'], ['rr', 'entry', 'S1 is at least 1.5 times the risk away'], STOP_CLOSE],
  gap: (ce, low = ce ? 'low' : 'high') => [['gap', 'entry', `Day opens gapped ${ce ? 'down below' : 'up above'} yesterday's close`], locked(`A candle closes back inside yesterday's ${low}`), ['retest', 'entry', `Retest of yesterday's ${low} holds`],
    locked('A candle crosses yesterday\'s close'), ['volume', 'entry', 'The cross has strong volume'], ['next', 'entry', `Next candle closes past the previous candle's ${ce ? 'high' : 'low'}`], STOP_CLOSE, RUN],
  fibpb: ce => [locked('Pullback reaches the trend-based 0.618'), ['wick', 'entry', 'Long-wick rejection candle at 0.618'], locked(`A candle closes back ${ce ? 'above' : 'below'} 0.618`),
    ['confirm', 'entry', `The next candle is ${ce ? 'green and closes higher' : 'red and closes lower'}`], ['open_above', 'entry', `It also opens ${ce ? 'above' : 'below'} that close`],
    ['valid', 'entry', 'Cancel on a close past the 0.786 retracement or the swing start'], STOP_CLOSE, RUN],
  failfib: ce => [locked('Price reaches the trend-based 0.618 and a candle closes beyond it'), ['fail', 'entry', 'Cancel on a close back past that 0.618'], locked(`Second Fib over that move: a bounce to its 0.618, then a close back ${ce ? 'above' : 'below'} it`),
    ['confirm', 'entry', `The next candle is ${ce ? 'green and closes higher' : 'red and closes lower'}`], ['open_above', 'entry', `It also opens ${ce ? 'above' : 'below'} that close`],
    ['valid', 'entry', 'Cancel on a close past the second 0.786 retracement or the swing end'], STOP_CLOSE, ['stop05', 'stop', 'Stop at the second 0.5 level (off: the failed bounce)'], RUN],
  e9v: ce => [locked(`9 EMA crosses ${ce ? 'above' : 'below'} VWAP`), ['already', 'entry', `Also when the 9 EMA is already ${ce ? 'above' : 'below'} VWAP from the open: a ${ce ? 'green' : 'red'} candle wholly ${ce ? 'above' : 'below'} VWAP`], ['pull', 'entry', `Pullback to the 9 EMA, then a close past that candle's ${ce ? 'high' : 'low'}`], ['novwap', 'entry', 'The pullback must not touch VWAP'], ['vwap', 'entry', `That close is ${ce ? 'above' : 'below'} VWAP`],
    ['confirm', 'entry', `The next candle closes past that one, without a long wick`], ['open', 'entry', `Entry past the day's first candle: ${ce ? 'its high if green, low if red' : 'its low if green, high if red'} (else wait)`], ['sr', 'entry', `No ${ce ? 'resistance' : 'support'} just ahead (else wait)`], STOP_CLOSE, ['ema_exit', 'stop', `Exit on a ${ce ? 'red' : 'green'} candle that opens and closes ${ce ? 'below' : 'above'} the 9 EMA`], ['reject_exit', 'stop', 'Exit: rejection candle, then a close past it']],
  band: ce => [locked(`A candle closes ${ce ? 'above' : 'below'} VWAP`), locked(`Pullback candle, then a close past its ${ce ? 'high' : 'low'}`),
    ['band', 'entry', `That close is also ${ce ? 'above the upper' : 'below the lower'} band`], ['vwap', 'entry', `That close is ${ce ? 'above' : 'below'} VWAP`], ['colour', 'entry', `That candle is ${ce ? 'green' : 'red'}`], ['open_above', 'entry', `It also opens ${ce ? 'above' : 'below'} those levels`], ['skip_touch', 'entry', 'Skip the setup if the pullback touches VWAP'],
    STOP_CLOSE, ['targets', 'stop', `Targets: yesterday's ${ce ? 'last higher low, then its high' : 'last lower high, then its low'}`], ['vwap_exit', 'stop', `Exit on a ${ce ? 'red' : 'green'} candle that opens and closes ${ce ? 'below' : 'above'} VWAP`], ['band_exit', 'stop', 'Exit: 70% of a candle\'s body back inside the band'], RUN],
  brej: ce => [locked(`A candle closes back inside the ${ce ? 'lower' : 'upper'} band`), ['confirm', 'entry', `Next candle is ${ce ? 'green' : 'red'} and closes past its ${ce ? 'high' : 'low'}`],
    ['room', 'entry', 'Skip if the other band is nearer than the stop'], ['first', 'entry', `Skip near the day's first candle ${ce ? 'low' : 'high'}`], STOP_CLOSE, ['band_stop', 'stop', `The stop also needs that close ${ce ? 'below the lower' : 'above the upper'} band`], RUN],
};
const DOC_DEFAULT_OFF = ['pivot:close', 'fibpb:wick', 'fibpb:open_above', 'failfib:open_above', 'band:skip_touch', 'band:band_exit', 'e9v_ce:vwap', 'e9v:open', 'e9v:sr', 'e9v:reject_exit', 'gap:run', 'fibpb:run', 'failfib:run', 'band:run', 'brej:run'];
/** One strategy's conditions with what is ticked: [{id, section, label, locked, on, def}]; `flip` = the ids changed from their default. */
export function docConditions(strategy, flip = '') {
  if (!isDoc(strategy)) return [];
  const kind = strategy.slice(4, -3), changed = String(flip || '').split(',');
  const ce = !['doc_pivot_pe', 'doc_gap_pe', 'doc_fibpb_pe', 'doc_failfib_pe', 'doc_e9v_pe', 'doc_band_pe', 'doc_brej_pe'].includes(strategy);
  return DOC_CONDITIONS[kind](ce).map(([id, section, label, isLocked]) => {
    const def = !(DOC_DEFAULT_OFF.includes(`${kind}:${id}`) || DOC_DEFAULT_OFF.includes(`${strategy.slice(4)}:${id}`));
    return { id, section, label, locked: !!isLocked, def, on: isLocked || (changed.includes(id) ? !def : def) };
  });
}
/** The owner's four strategies (backend/own_strategies.py): each shows only its own fields. */
export const OWN_NAMES = { r_cpr: 'S1. CPR + VWAP breakout', r_pivot: 'S2. VWAP + Pivot Points', r_smc: 'S3. SMC sweep + BOS + FVG + OTE', r_orb: 'S4. First 15 min high/low + VWAP', r_cprorb: 'S5. CPR + VWAP + first 15 min', r_levels: 'S6. CPR + Support / Resistance', r_orbx: 'S7. First 5-min candle breakout', r_ce: 'S8. Chandelier Exit trend flip' };
export const isOwn = s => Object.hasOwn(OWN_NAMES, s);
export const OWN_SETTINGS = { ...CE_SETTINGS, stop_mode: 'rule', target_mode: 'rule', stop_pts: 30, target_pts: 60, own_max_away: 50, own_retest: true, own_skip_shapes: true, own_break: true, own_vol: 1.5, own_sr_near: 30, own_colour: true, own_body: true, own_reverse: true, own_buffer: 0.2, own_inside: true, own_pa_entry: true, own_pa_exit: true, own_trail: false, own_half: true,
  max_trades: 3, room_min: 0, trail_mode: 'none', last_signal: '14:30', sectors: 'off', reject_on: false, r2_on: false, flat_on: false, near_on: false, swing_on: false };
const OWN_TEXT = {
  r_cpr: 'a candle opens and closes beyond the CPR and VWAP (gap day: only after a retest of the pivot), entry at its close', r_pivot: 'a candle closes across VWAP',
  r_smc: 'liquidity sweep, break of structure, fair value gap, then the 0.62-0.79 retracement', r_orb: 'the 9:15-9:30 candle\'s high (green) or low (red) is closed beyond, entry on the pullback candle\'s high / low, above / below VWAP (a failed break: the other side)',
  r_cprorb: 'a close beyond the 9:15-9:30 high / low, the CPR and VWAP, a retracement to that level, entry on its candle\'s high / low',
  r_levels: 'a green candle reverses from S1 / S2 (PE: red, from R1 / R2) or holds the CPR / another line from above (PE: below), only after a swing low and high with the low holding (PE: the mirror), entry on its high / low',
  r_orbx: 'the first 5-minute candle\'s high / low is the range (a failed break: that side can signal again)',
};
export const isSr = s => s === 'vwap_sr' || s === 'vwap_sr_cpr' || s === 'vwap_sr_stock';
/** The latest "no new trades after" time a strategy can use: the two with their own entry rules and the five built on candles run to 15:00; the CPR / VWAP signal strategies stop at 14:30. */
export const lastEntry = st => st === 'r_ce' ? '15:15' : isSr(st) || isDoc(st) || isOwn(st) || ['smc', 'liq', 'ema', 'vwma', 'fib'].includes(st) ? '15:00' : '14:30';
/** What picking VWAP + support / resistance sets, so a run matches its Telegram alerts (one CE and one PE a day). */
/** S8 starts with the market, as its TradingView script does. */
export const S8_SETTINGS = { ...OWN_SETTINGS, first_entry: '09:15' };
export const SR_SETTINGS = { stop_mode: 'rule', target_mode: 'rule', max_trades: 2, last_signal: '15:00' };
/** What picking Smart Money Concepts + VWAP sets: the order block's stop, a target of 2x the risk. */
export const SMC_SETTINGS = { stop_mode: 'rule', target_mode: 'rr', target_rr: 2, max_trades: 2, room_min: 0, last_signal: '14:30' };
export const LIQ_SETTINGS = { stop_mode: 'rule', target_mode: 'rule', target_rr: 2, max_trades: 2, room_min: 0, last_signal: '14:30' };
/** What picking EMA 9/21 sets: the stop below the retest candle, out at the next crossover. */
export const EMA_SETTINGS = { stop_mode: 'rule', target_mode: 'cross', max_trades: 3, room_min: 0, trail_mode: 'none', last_signal: '14:30', sectors: 'off', reject_on: false, r2_on: false, flat_on: false, near_on: false, swing_on: false };
/** What picking EMA 9 + VWMA 20 sets: the stop beyond the crossover candle, out at a close past the VWMA. */
export const VWMA_SETTINGS = { stop_mode: 'rule', target_mode: 'none', max_trades: 5, room_min: 0, trail_mode: 'none', last_signal: '14:30', sectors: 'off', reject_on: false, r2_on: false, flat_on: false, near_on: false, swing_on: false };
/** What picking the Fibonacci extension sets: its own stop (beyond 0.5) and targets (1.0 and 2.0). */
export const FIB_SETTINGS = { stop_mode: 'rule', target_mode: 'rule', max_trades: 10, room_min: 0, trail_mode: 'none', last_signal: '14:30', sectors: 'off', reject_on: false, r2_on: false, flat_on: false, near_on: false, swing_on: false };
/** "cpr_vwap_ab" is the entry & hammer rules with entry rules A and B always on (as the engine runs it). */
const withFixedRules = p => p.strategy === 'cpr_vwap_ab' ? { ...p, strategy: 'cpr_vwap_rules', r2_on: true, flat_on: true } : p;
/** Plain words for the stop / target settings of a run (exported for tests). */
export function sltpText(p) {
  const out = sltpRules(p);
  return p.reject_on && !['ema', 'vwma', 'fib'].includes(p.strategy) && !isDoc(p.strategy) ? `${out} · exit at the close of a candle rejected within ${p.reject_near ?? 10}${p.unit === 'pct' ? '%' : ' pts'} of a resistance (CE) / support (PE)` : out;
}

function sltpRules(p) {
  p = withFixedRules(p);
  const u = p.unit === 'pct' ? '%' : ' pts';
  if (p.strategy === 'r_ce') {
    p = { ...CE_SETTINGS, ...p };
    const line = 'the Chandelier line, moving with the trade', atr = `${p.ce_sl}× ATR`;
    const parts = { half: `half at ${p.ce_tp1}R, the rest at ${p.ce_tp2}R`, thirds: `a third each at ${p.ce_tp1}R, ${p.ce_tp2}R and ${p.ce_tp3}R`, tp1: `all at ${p.ce_tp1}R`, tp2: `all at ${p.ce_tp2}R`, tp3: `all at ${p.ce_tp3}R`, none: 'no target' }[p.ce_book];
    return [`a close beyond the Chandelier band (${p.ce_atr} candles, ${p.ce_mult}× ATR, highest / lowest ${p.ce_close ? 'close' : 'high / low'}) turns the trend, entry at the next open`,
      p.ce_filter === 'none' ? '' : `close smoothed by ${p.ce_filter === 'kalman' ? 'a Kalman filter' : 'LLAMA'} (${p.ce_filter_len})`,
      p.ce_wm ? `waits for a W (CE) / M (PE) to break its middle, or one that broke in the ${p.ce_wm_recent} candles before` : '', p.ce_conf ? `the entry candle must close with ${p.ce_conf_pct}% of its body beyond ${p.ce_conf_at === 'line' ? 'the line the signal broke' : "the signal candle's close"}, within ${p.ce_conf_wait} candles` : '', p.ce_near ? `no entry within ${p.ce_near_atr}× ATR of the band (PE: green line, CE: red line): waits up to ${p.ce_near_wait} candles for a red (CE: green) candle to close ${p.ce_near_by === 'clear' ? 'that far ' : ''}beyond it` : '', p.ce_wide > 0 ? `skips when the last ${p.ce_atr} closes span over ${p.ce_wide}× ATR` : '',
      p.ce_adx ? `ADX(${p.ce_adx_len}) at least ${p.ce_adx_min}` : '', p.ce_htf ? `with the ${p.ce_htf_tf === 1440 ? 'daily' : `${p.ce_htf_tf}-minute`} EMA ${p.ce_htf_len}` : '',
      `stop ${p.stop_mode === 'points' ? `${p.stop_pts}${u}` : p.ce_stop === 'atr' ? atr : p.ce_stop === 'line' ? line : `${atr}, then ${line}`}`,
      p.target_mode === 'points' ? `target ${p.target_pts}${u}` : parts, p.ce_be && p.target_mode !== 'points' && ['half', 'thirds'].includes(p.ce_book) ? 'stop to the entry after the first part' : '',
      p.ce_flip ? 'out when the trend turns' : ''].filter(Boolean).join(' · ');
  }
  if (isOwn(p.strategy)) {
    const sl = p.stop_mode === 'points' ? `stop ${p.stop_pts}${u}` : p.strategy === 'r_smc' ? 'stop beyond the sweep candle' : p.strategy === 'r_cpr' ? 'stop when a candle opens and closes back across VWAP' : ['r_pivot', 'r_orb', 'r_cprorb'].includes(p.strategy) ? 'stop on a close beyond the crossover candle' : p.strategy === 'r_levels' ? 'stop on a close back across that line' : p.strategy === 'r_orbx' ? 'stop 1.5× ATR, at least 0.3% of price' : 'stop on a close back across VWAP';
    const rule = p.strategy === 'r_orbx' ? (p.own_half === false ? 'exit at 1R' : 'targets 1R (half) then 2R') : p.strategy === 'r_levels' ? (p.own_half === false ? 'exit at the next line' : 'targets the next line (half), then the one after') : p.own_half === false ? 'exit at R1 / S1' : 'targets R1 / S1 (half) then R2 / S2';
    const tp = p.target_mode === 'points' ? `target ${p.target_pts}${u}` : p.target_mode === 'lock' ? `${rule}; after ${p.target_pts}${u}, out on a reversal candle before Target 1 (after it, the stop is there)` : rule;
    return [OWN_TEXT[p.strategy], p.strategy === 'r_cpr' && p.own_max_away > 0 ? `skips a candle closing over ${p.own_max_away}${u} from the CPR or VWAP` : '', p.strategy === 'r_orbx' ? (p.own_retest !== false ? 'CE: a red candle reaching above the range high and closing above VWAP, in when its high is crossed (PE mirrored)' : `entry at the next open after a close beyond the range by ${p.own_buffer ?? 0.2}% of price`) : '', p.strategy === 'r_orbx' && p.own_inside !== false ? 'also a close back inside the first candle, above VWAP (CE) / below it (PE), in at that close' : '', p.strategy === 'r_cprorb' && p.own_reverse !== false ? 'also a turn from S1 / S2 (PE: R1 / R2)' : '', p.strategy === 'r_orb' && p.own_vol !== 0 ? `breakout volume at least ${p.own_vol ?? 1.5}× average` : '', p.strategy === 'r_pivot' && p.own_body !== false ? 'signal candle green above VWAP (CE), red below it (PE)' : '', p.strategy === 'r_orb' && p.own_colour !== false ? 'skips a red signal candle for CE (green for PE)' : '', p.strategy === 'r_orb' && p.own_sr_near !== 0 ? `skips a CE with earlier resistance (PE: support) within ${p.own_sr_near ?? 30}${u}` : '', ['r_cpr', 'r_pivot'].includes(p.strategy) && p.own_retest !== false ? 'waits for the retracement' : '', p.strategy === 'r_cpr' && p.own_skip_shapes !== false ? 'skips a doji or hammer signal candle' : '', ['r_cpr', 'r_pivot'].includes(p.strategy) && p.own_break !== false ? 'enters when the signal candle high / low is crossed' : '', sl, tp, p.own_trail ? 'trailing stop' : '', p.own_pa_entry === false || p.strategy === 'r_orb' ? '' : 'price-action entry', p.own_pa_exit === false ? '' : 'exit on an opposite engulfing candle'].filter(Boolean).join(' · ');
  }
  if (isDoc(p.strategy)) {
    const kind = p.strategy.slice(4, -3);
    const extra = [['band', 'brej'].includes(kind) ? `band ${p.doc_sd ?? 2} SD` : '', ['fibpb', 'failfib'].includes(kind) ? `swing of ${p.doc_swing ?? 3} average candles or more` : '', p.stop_mode === 'points' ? `fixed stop ${p.stop_pts}${u}, on a touch` : '', p.target_mode === 'points' ? `fixed target ${p.target_pts}${u} in place of the sheet\'s targets` : '', p.doc_trail ? 'stop trails each new higher low / lower high' : '', p.doc_max_stop > 0 ? `skip a stop wider than ${p.doc_max_stop}${u}` : '', docConditions(p.strategy, p.doc_flip).some(x => x.on !== x.def) ? 'conditions changed' : '', kind === 'brej' && p.doc_half ? 'Target 1 at VWAP' : ''].filter(Boolean);
    return [DOC_TEXT[kind], ...extra, p.max_trades > 1 ? `up to ${p.max_trades} trades a day` : '', p.last_signal ? `no new trades after ${p.last_signal}` : ''].filter(Boolean).join(' · ');
  }
  if (p.strategy === 'ema') {
    const sl = p.stop_mode === 'day' ? "stop at the option's day low before the entry" : p.stop_mode === 'points' ? `stop ${p.stop_pts}${u}` : `stop ${p.ema_buffer ?? 1}${u} beyond the retest candle`;
    const tp = p.stop_mode === 'day' ? 'target at its day high (none when already there)' : p.target_mode === 'points' ? `target ${p.target_pts}${u}` : p.target_mode === 'reject' ? `exit at the close of a candle rejected within ${p.reject_near ?? 10}${u} of a resistance (CE) / support (PE)` : 'exit at the next EMA crossover';
    return `9 EMA crosses the 21 on a green (CE) / red (PE) candle, a candle of that colour retests the 9 without touching the 21 and closes back beyond it, entry when the next candle breaks it · ${sl} · ${tp}${p.max_trades > 1 ? ` · up to ${p.max_trades} trades a day` : ''}${p.last_signal ? ` · no new trades after ${p.last_signal}` : ''}`;
  }
  if (p.strategy === 'fib') {
    const sl = p.stop_mode === 'day' ? "stop at the option's day low before the entry" : p.stop_mode === 'points' ? `stop ${p.stop_pts}${u}` : `stop ${p.fib_buffer ?? 10}${u} beyond 0.5`;
    const tp = p.stop_mode === 'day' ? 'target at its day high (none when already there)' : 'half at 1.0 (stop to entry), the rest at 2.0';
    const wait = p.fib_near_on && p.fib_near > 0 ? ` · an entry within ${p.fib_near}${u} of yesterday's high / R1 / the CPR / the first 15 minutes' high (CE) or low / S1 / the CPR / low (PE) waits for a close beyond it` : '';
    return `Fib of the swing from the day low (CE) / high (PE), ${p.fib_leg ?? 80}${u} or more: retracement to 0.618, a close back beyond it, then a candle closing past the one before${p.fib_one_side === false ? '' : " · only the side of the day's bigger swing"}${wait} · ${sl} · ${tp}${p.max_trades > 1 ? ` · up to ${p.max_trades} trades a day` : ''}${p.last_signal ? ` · no new trades after ${p.last_signal}` : ''}`;
  }
  if (p.strategy === 'vwma') {
    const sl = p.stop_mode === 'day' ? "stop at the option's day low before the entry" : p.stop_mode === 'points' ? `stop ${p.stop_pts}${u}` : `stop ${p.vwma_buffer ?? 10}${u} beyond the crossover candle`;
    const tp = p.stop_mode === 'day' ? 'target at its day high (none when already there)' : 'exit at a candle closing past the VWMA';
    return `9 EMA crosses the 20 VWMA (both on hlc3) on a green (CE) / red (PE) candle, a candle of that colour retests the 9 EMA, entry when price breaks it; a close past the VWMA first cancels · ${sl} · ${tp}${p.max_trades > 1 ? ` · up to ${p.max_trades} trades a day` : ''}${p.last_signal ? ` · no new trades after ${p.last_signal}` : ''}`;
  }
  if (p.strategy === 'liq') {
    const zone = { fvg: 'the fair value gap', ob: 'the order block' }[p.liq_entry] || 'the fair value gap or the order block';
    const sl = p.stop_mode === 'day' ? "stop at the option's day low before the entry" : p.stop_mode === 'points' ? `stop ${p.stop_pts}${u}` : p.stop_mode === 'vwap' ? `stop ${p.vwap_stop}${u} beyond the VWAP` : `stop ${p.liq_buffer ?? 5}${u} beyond the sweep`;
    const tp = { day: 'target at its day high (none when already there)', none: 'no target', points: `target ${p.target_pts}${u}`, rr: `target ${p.target_rr}R`, level: 'target next level', sr: `target ${p.target_pts}${u}, or a support / resistance from ${p.target_min}${u} before it`, turn: `target ${p.target_pts}${u}, or a 15-minute support / resistance from ${p.target_min}${u} before it` }[p.target_mode] || `target the next untouched liquidity at least the risk away, else ${p.target_rr}R`;
    const tr = p.trail_mode === 'breakeven' ? ` · stop to entry at +${p.trail_trigger}${u}` : p.trail_mode === 'trail' ? ` · trail ${p.trail_gap}${u} behind from +${p.trail_trigger}${u}` : '';
    return `liquidity sweep${p.liq_gap_open ? ' (or a gap open taken back)' : ''}, then a gap of ${p.liq_gap ?? 3}${u} or more${p.liq_mss === false ? '' : ' that breaks structure'}, entry on the return to ${zone} (within ${p.liq_wait ?? 12} candles)${p.liq_vwap ? ", on the VWAP's side" : ''} · ${sl} · ${tp}${tr}${p.max_trades > 1 ? ` · up to ${p.max_trades} trades a day` : ''}${p.last_signal ? ` · no new trades after ${p.last_signal}` : ''}`;
  }
  if (p.strategy === 'smc') {
    const which = { all: 'every internal CHoCH or BOS', ob: 'a retest of the order block' }[p.smc_entry] || 'an internal CHoCH';
    const sl = p.stop_mode === 'day' ? "stop at the option's day low before the entry" : p.stop_mode === 'points' ? `stop ${p.stop_pts}${u}` : p.stop_mode === 'vwap' ? `stop ${p.vwap_stop}${u} beyond the VWAP` : `stop ${p.smc_buffer ?? 5}${u} beyond the order block / swing`;
    const tp = { day: 'target at its day high (none when already there)', none: 'no target', points: `target ${p.target_pts}${u}`, rr: `target ${p.target_rr}R`, level: 'target next level', sr: `target ${p.target_pts}${u}, or a support / resistance from ${p.target_min}${u} before it`, turn: `target ${p.target_pts}${u}, or a 15-minute support / resistance from ${p.target_min}${u} before it` }[p.target_mode] || 'no target';
    const tr = p.trail_mode === 'breakeven' ? ` · stop to entry at +${p.trail_trigger}${u}` : p.trail_mode === 'trail' ? ` · trail ${p.trail_gap}${u} behind from +${p.trail_trigger}${u}` : '';
    return `${which}, CE only above the VWAP and PE below · ${sl} · ${tp}${tr}${p.max_trades > 1 ? ` · up to ${p.max_trades} trades a day` : ''}${p.last_signal ? ` · no new trades after ${p.last_signal}` : ''}`;
  }
  if (isSr(p.strategy)) {                                              // its own entries; only the stop / target / trailing can be changed
    const stock = p.strategy === 'vwap_sr_stock';
    const which = stock ? 'Rule 1 only (for stocks)' : { 1: 'Rule 1 only', 2: 'Rule 2 only' }[p.sr_rules] || 'Rule 1 and Rule 2';
    const sl = p.stop_mode === 'day' ? "stop at the option's day low before the entry" : p.stop_mode === 'points' ? `stop ${p.stop_pts}${u}` : p.stop_mode === 'vwap' ? `stop ${p.vwap_stop}${u} beyond the VWAP` : "the rule's stop";
    if (stock && p.stop_mode === 'rule' && p.target_mode === 'rule') return `${which} · stop at least ${p.sr_floor ?? 0.3}% of the price · target a 15-minute support / resistance between 1× and ${p.sr_target_r ?? 2}× the stop, else ${p.sr_target_r ?? 2}× the stop · one CE and one PE a day${p.last_signal ? ` · no new trades after ${p.last_signal}` : ''}`;
    const tp = { day: 'target at its day high (none when already there)', none: 'no target', points: `target ${p.target_pts}${u}`, rr: `target ${p.target_rr}R`, level: 'target next level', sr: `target ${p.target_pts}${u}, or a support / resistance from ${p.target_min}${u} before it`, turn: `target ${p.target_pts}${u}, or a 15-minute support / resistance from ${p.target_min}${u} before it` }[p.target_mode] || `target ${p.sr_fixed ?? 100}${u}, or a 15-minute support / resistance from ${p.sr_room ?? 20}${u} before it`;
    const tr = p.trail_mode === 'breakeven' ? ` · stop to entry at +${p.trail_trigger}${u}` : p.trail_mode === 'trail' ? ` · trail ${p.trail_gap}${u} behind from +${p.trail_trigger}${u}` : '';
    const cpr = p.strategy === 'vwap_sr_cpr' ? ' · skip when the CPR is within 30 pts ahead, or the entry is inside it' : '';
    const rej = +p.sr_skip > 0 ? ` · skip when price was rejected 20–${p.sr_skip} pts ahead` : '';
    return `${which}${cpr}${rej} · ${sl} · ${tp}${tr}${p.max_trades > 1 ? ' · one CE and one PE a day' : ' · the first trade of the day only'}${p.last_signal ? ` · no new trades after ${p.last_signal}` : ''}`;
  }
  const vw = ['vwap', 'cpr_vwap', 'cpr_vwap_late', 'cpr_vwap_rules', 'vwap_early', 'vwap_simple', 'vwap_trendline'].includes(p.strategy);
  const stop = p.stop_mode === 'day' ? "stop at the option's day low before the entry" : p.stop_mode === 'points' ? `stop ${p.stop_pts}${u}` : p.stop_mode === 'vwap' ? `stop ${p.vwap_stop}${u} beyond the VWAP`
    : `stop beyond the ${vw ? 'signal candle' : 'sweep'} +${p.buffer}${u} (${p.min_risk}–${p.max_risk}${u})`;
  const tgt = { day: "target at its day high (none when already there)", none: 'no target', points: `target ${p.target_pts}${u}`, rr: `target ${p.target_rr}R`, level: 'target next level', sr: `target ${p.target_pts}${u}, or a support / resistance from ${p.target_min}${u} before it`, turn: `target ${p.target_pts}${u}, or a 15-minute support / resistance from ${p.target_min}${u} before it` }[p.target_mode] || 'no target';
  const trail = p.trail_mode === 'breakeven' ? ` · stop to entry at +${p.trail_trigger}${u}`
    : p.trail_mode === 'trail' ? ` · trail ${p.trail_gap}${u} behind from +${p.trail_trigger}${u}` : '';
  const vwEntry = { hl: 'higher low + breakout', rejection: `rejection (wick ≥ ${p.rej_wick}× body) + green candle`, either: `higher low + breakout or rejection (wick ≥ ${p.rej_wick}× body)` }[p.vwap_entry || 'either'];
  const pull = p.vwap_entry !== 'rejection' && p.vwap_pullback === 'any' ? ' (the higher low may touch the VWAP)' : '';
  const side = ['cpr_vwap', 'cpr_vwap_late', 'cpr_vwap_rules'].includes(p.strategy) ? (p.cpr_side === 'vwap' ? ' · CE only with the close and the VWAP above the CPR, PE below' : ' · CE only on a close above the CPR, PE below') : '';
  const early = p.strategy === 'vwap_early' ? ` · enter on the VWAP cross candle (close ≥ ${p.early_cross}${u} beyond, body ≥ half the range, ≤ ${p.early_chop} crosses in 12 candles${p.early_flat > 0 ? `, VWAP moved ≥ ${p.early_flat}${u} in 12 candles from 10:00` : ''})${p.early_reverse === 'off' ? '' : ' · an opposite cross exits and reverses'}` : '';
  const simple = p.strategy === 'vwap_simple' ? ` · a candle closes across the VWAP; enter after the next candle if it is green / red and closes beyond that candle's high / low, else when price breaks it within ${p.rej_wait} candles${p.simple_gap > 0 ? ` · first candle more than ${p.simple_gap}${u} above the CPR top: CE only, below it: PE only` : ''}` : '';
  const trend = p.strategy === 'vwap_trendline' ? ` · enter after a close beyond a trendline through two swing highs (CE) / lows (PE), ${p.trend_swing} candles each side, on the same side of the VWAP` : '';
  const entry = trend ? trend : simple ? simple : early || vw ? early || ` · after a VWAP cross: ${vwEntry}${pull}, within ${p.rej_wait} candles${side}` : p.entry === 'rejection' ? ` · enter on a CPR rejection (wick ≥ ${p.rej_wick}× body, within ${p.rej_wait} candles)`
    : p.entry === 'structure' ? ` · enter on a higher low / lower high (within ${p.rej_wait} candles)` : '';
  const late = p.last_signal && p.last_signal !== '14:30' ? ` · no new trades after ${p.last_signal}` : '';
  const names = (p.sector_list && p.sector_list.length ? p.sector_list : ['Financials', 'IT', 'Energy']).join(', ');
  const sect = { all: ` · sectors ${names} all with the trade since the open`, two: ` · sectors ${names}: all but one with the trade since the open` }[p.sectors] || '';
  const per = p.max_trades > 1 ? ` · up to ${p.max_trades} trades a day` : '';
  const colour = !vw && p.candle === 'match' ? ' · signal candle red for PE / green for CE' : '';
  const near = ['cpr_vwap', 'cpr_vwap_late', 'cpr_vwap_rules'].includes(p.strategy) && p.near_on && p.near_pts > 0 ? ` · no entry within ${p.near_pts}${u} of an earlier swing high (CE) / low (PE)` : '';
  const from = p.first_entry && p.first_entry !== '09:30' ? ` · no entry before ${p.first_entry}` : '';
  const chase = p.strategy === 'cpr_vwap_late' ? ` · no entry if the signal candle already closed ${p.late_move}${u}+ beyond the cross candle's close` : '';
  const rules = p.strategy === 'cpr_vwap_rules' ? [
    p.rules_move_on !== false && p.rules_move > 0 ? ` · first candle of the day moved ${p.rules_move}${u}+ (green above the VWAP / red below it) and the next candle is green / red the same way and closes on the same side: enter at the candle after` : '',
    p.rules_early_on !== false && p.rules_early > 0 ? ` · a signal candle that moved ${p.rules_early}${u}+ (high to low) is entered at the next candle` : '',
    p.rules_break_on !== false && p.rules_break > 0 ? ` · enter when price breaks the signal candle's high (CE) / low (PE) within ${p.rules_break} candles` : '',
    p.rules_hammer_on !== false && p.rules_hammer > 0 ? ` · stop at the low / high of a strong hammer / inverted hammer signal candle (tail ≥ ${p.rules_hammer}× body)` : ''].join('') : '';
  const skips = (p.r2_on ? ` · no entry within ${p.r2_pts}${u} of R2 (CE) / S2 (PE)` : '')
    + (p.flat_on ? ` · before 12:00 no entry with the day's high / low ${p.flat_near}${u}+ ahead and the VWAP moved under ${p.flat_move}${u} in 30 minutes` : '');
  return `${stop} · ${tgt}${trail}${entry}${from}${near}${skips}${chase}${rules}${colour}${sect}${late}${per}${p.room_min > 0 ? ` · skip if next level < ${p.room_min}${u}` : ''}${p.swing_on ? ' · only with the swing structure (CE after a higher low, PE after a lower high)' : ''}`;
}

/** How full the loading bar is (0-100) from the server's progress text "… (2 of 5)", or null when there is nothing to count (one symbol). */
export function progressPct(text) {
  const m = /\((\d+) of (\d+)\)/.exec(text || '');
  return m && +m[2] > 1 ? Math.round((+m[1] - 1) / +m[2] * 100) : null;
}
/** Seconds since a run started, as "42s" or "2m 05s". */
export function elapsedText(seconds) {
  const s = Math.max(0, Math.floor(seconds));
  return s < 60 ? `${s}s` : `${Math.floor(s / 60)}m ${String(s % 60).padStart(2, '0')}s`;
}

/** The distance settings that change with the unit, and a value converted between Nifty points and % of price (at Nifty 25,000). */
export const DISTANCE_KEYS = ['doc_max_stop', 'doc_near', 'buffer', 'min_risk', 'max_risk', 'stop_pts', 'target_pts', 'target_min', 'room_min', 'trail_trigger', 'trail_gap', 'vwap_stop', 'early_cross', 'early_flat', 'late_move', 'rules_move', 'rules_early', 'near_pts', 'simple_gap', 'own_max_away', 'own_sr_near', 'r2_pts', 'flat_near', 'flat_move', 'smc_buffer', 'reject_near', 'liq_gap', 'liq_buffer', 'ema_buffer', 'vwma_buffer', 'fib_leg', 'fib_buffer', 'fib_near'];
export function convertDistance(v, to, price = 25000) {
  const x = to === 'pct' ? v / (price / 100) : v * (price / 100);
  return +x.toFixed(to === 'pct' ? 4 : 1);
}

/** A strategy's own settings are written in points; in % mode its distances are converted before they go into the boxes. */
export function inUnit(settings, unit) {
  return Object.fromEntries(Object.entries(settings).map(([k, v]) => [k, unit === 'pct' && DISTANCE_KEYS.includes(k) ? convertDistance(v, 'pct') : v]));
}

/** Pure checks on the form (exported for tests). */
export function formProblem({ symbols, start, end, today = new Date(), ...p }) {
  p = withFixedRules(p);
  if (!symbols.length) return 'Pick at least one symbol.';
  if (p.lots !== undefined && !(Number.isInteger(p.lots) && p.lots >= 1 && p.lots <= 100)) return 'Lots a trade: a whole number from 1 to 100.';
  if (p.lot_qty !== undefined && !(Number.isInteger(p.lot_qty) && p.lot_qty >= 0 && p.lot_qty <= 100000)) return 'Lot size: a whole number (0 = the exchange lot).';
  if (p.last_signal !== undefined && !(/^\d\d:\d\d$/.test(p.last_signal) && p.last_signal >= '09:30' && p.last_signal <= lastEntry(p.strategy))) return `No new trades after: ${p.last_signal ? `${p.last_signal} is outside the allowed times. Pick` : 'pick'} a time from 09:30 to ${lastEntry(p.strategy)}${p.strategy === 'r_ce' ? ' (open trades are closed at 15:15)' : ''}.`;
  if (p.sectors && p.sectors !== 'off' && p.sector_list !== undefined && !p.sector_list.length) return 'Tick at least one sector for the sector check.';
  if (p.tf !== undefined && ![1, 3, 5, 10, 15, 30, 60].includes(p.tf)) return 'Pick a candle timeframe: 1, 3, 5, 10, 15, 30 or 60 minutes.';
  if (p.max_trades !== undefined && !(Number.isInteger(p.max_trades) && p.max_trades >= 1 && p.max_trades <= 10)) return 'Max trades a day: a whole number from 1 to 10.';
  if (p.stop_mode === 'sweep' && !(p.max_risk > 0)) return 'The widest stop must be more than 0 points.';
  if (p.stop_mode === 'sweep' && p.min_risk > p.max_risk) return 'The least stop must not be more than the widest stop.';
  if (p.stop_mode === 'points' && !(p.stop_pts > 0)) return 'The stop must be more than 0 points.';
  if (p.stop_mode === 'vwap' && !['vwap', 'cpr_vwap', 'cpr_vwap_late', 'cpr_vwap_rules', 'vwap_early', 'vwap_simple', 'vwap_trendline', 'vwap_sr', 'vwap_sr_cpr', 'vwap_sr_stock', 'smc', 'liq'].includes(p.strategy)) return 'The VWAP stop is for the VWAP strategies.';
  if (p.stop_mode === 'vwap' && !(p.vwap_stop > 0)) return 'The distance beyond the VWAP must be more than 0.';
  if (['vwap', 'cpr_vwap', 'cpr_vwap_late', 'cpr_vwap_rules', 'vwap_simple'].includes(p.strategy) && !(p.rej_wait >= 1 && p.rej_wait <= 60)) return 'Wait 1 to 60 candles after the VWAP cross.';
  if (p.strategy === 'cpr_vwap_rules' && !(p.rules_move >= 0 && p.rules_early >= 0 && p.rules_hammer >= 0)) return 'The rule distances must be 0 or more (0 = rule off).';
  if (p.strategy === 'cpr_vwap_rules' && !(Number.isInteger(p.rules_break) && p.rules_break >= 0 && p.rules_break <= 60)) return 'Rule 3: a whole number of candles from 0 to 60 (0 = off).';
  if (p.r2_on && !(p.r2_pts >= 0)) return 'Entry rule A: the distance must be 0 or more.';
  if (p.flat_on && !(p.flat_near >= 0 && p.flat_move >= 0)) return 'Entry rule B: the distances must be 0 or more.';
  if (isDoc(p.strategy) && p.doc_sd !== undefined && !(p.doc_sd >= 0.5 && p.doc_sd <= 4)) return 'VWAP band width: from 0.5 to 4 standard deviations.';
  if (p.strategy === 'r_ce') {
    const whole = (k, name, max) => p[k] === undefined || (Number.isInteger(p[k]) && p[k] >= 1 && p[k] <= max) ? '' : `${name}: a whole number from 1 to ${max}.`;
    const bad = whole('ce_atr', 'ATR length', 500) || whole('ce_htf_len', 'Higher timeframe EMA length', 200) || whole('ce_adx_len', 'ADX length', 200) || whole('ce_filter_len', 'Smoothing length', 200);
    if (bad) return bad;
    for (const [k, name, max] of [['ce_mult', 'ATR multiplier', 20], ['ce_sl', 'Stop (× ATR)', 20], ['ce_tp1', 'Target 1', 50], ['ce_tp2', 'Target 2', 50], ['ce_tp3', 'Target 3', 50]]) if (p[k] !== undefined && !(p[k] >= 0.1 && p[k] <= max)) return `${name}: from 0.1 to ${max}.`;
    for (const [k, name, lo, hi, int] of [['ce_wm_tol', 'W / M: difference between the two lows / highs', 0, 10], ['ce_wm_height', 'W / M: height', 0, 20], ['ce_wm_wait', 'W / M: candles to break out', 1, 100, true], ['ce_wm_recent', 'W / M: candles before the signal', 0, 100, true], ['ce_wide', 'Skip wide swings', 0, 50], ['ce_conf_pct', 'Entry candle: % beyond the entry point', 1, 100], ['ce_conf_wait', 'Entry candle: candles to wait', 1, 100, true], ['ce_near_atr', 'Near the line: distance', 0, 10], ['ce_near_wait', 'Near the line: candles to wait', 1, 100, true]])
      if (p[k] !== undefined && !(p[k] >= lo && p[k] <= hi && (!int || Number.isInteger(p[k])))) return `${name}: ${int ? 'a whole number ' : ''}from ${lo} to ${hi}.`;
    if (p.ce_adx_min !== undefined && !(p.ce_adx_min >= 0 && p.ce_adx_min <= 100)) return 'ADX threshold: from 0 to 100.';
    if (p.target_mode !== 'points' && ((['half', 'thirds'].includes(p.ce_book) && !(p.ce_tp1 < p.ce_tp2)) || (p.ce_book === 'thirds' && !(p.ce_tp2 < p.ce_tp3)))) return 'Each target must be farther than the one before it.';
  }
  if (p.fib_near_on && !(p.fib_near >= 0)) return 'The Fib support / resistance distance must be 0 or more.';
  if (p.near_on && !(p.near_pts >= 0)) return 'The support / resistance distance must be 0 or more.';
  if (p.strategy === 'vwap_trendline' && p.trend_swing !== undefined && !(Number.isInteger(p.trend_swing) && p.trend_swing >= 1 && p.trend_swing <= 10)) return 'Swing candles: a whole number from 1 to 10.';
  if (p.strategy === 'vwap_simple' && !(p.simple_gap >= 0)) return 'The CPR top distance must be 0 or more (0 = off).';
  if (p.strategy === 'cpr_vwap_late' && !(p.late_move > 0)) return 'The late-entry distance must be more than 0 points.';
  if (p.strategy === 'vwap_early' && !(Number.isInteger(p.early_chop) && p.early_chop >= 1 && p.early_chop <= 12)) return 'Max VWAP crosses: a whole number from 1 to 12.';
  if (p.strategy === 'vwap_early' && !(p.early_cross >= 0 && p.early_flat >= 0)) return 'The early cross distances must be 0 or more.';
  if (['points', 'sr', 'turn', 'lock'].includes(p.target_mode) && !(p.target_pts > 0)) return 'The target must be more than 0 points.';
  if ((p.target_mode === 'sr' || p.target_mode === 'turn') && !(p.target_min > 0)) return 'The least move for the support / resistance target must be more than 0.';
  if (p.target_mode === 'rr' && !(p.target_rr > 0)) return 'The target multiple must be more than 0.';
  if (p.trail_mode && p.trail_mode !== 'none' && !(p.trail_trigger > 0)) return 'The trailing stop must start at more than 0.';
  if (p.trail_mode === 'trail' && !(p.trail_gap > 0)) return 'The trailing distance must be more than 0.';
  if ((p.entry === 'rejection' || p.entry === 'structure') && !(p.rej_wait >= 1 && p.rej_wait <= 60)) return 'Wait 1 to 60 candles for the rejection.';
  if (!start || !end || start > end) return 'Pick a start date on or before the end date.';
  if (FINE_DAYS[p.tf] && (Date.parse(iso(today)) - Date.parse(start)) / 86400000 > FINE_DAYS[p.tf]) return `Angel keeps only about ${FINE_DAYS[p.tf]} days of ${p.tf}-minute candles: pick a start date within the last ${FINE_DAYS[p.tf]} days.`;
  if ((Date.parse(iso(today)) - Date.parse(start)) / 86400000 > 1490) return 'Angel keeps about 4 years of 5-minute candles: pick a later start date.';
  return null;
}

/** Pure: the drawing for one day's trades. Returns { segments: [{key, title, color, style, from, to, value}], markers: [...] }.
    Times are the backtest's seconds (not shifted). Used by the chart below and by the tests. */
export function tradeDrawing(trades, candles) {
  const segments = [], markers = [];
  const startOf = ts => { let r = null; for (const c of candles) { if (c.t <= ts) r = c.t; else break; } return r; };
  const fmt = v => Number(v).toLocaleString('en-IN', { maximumFractionDigits: 2 });
  trades.forEach((tr, i) => {
    const ce = tr.dir > 0, n = trades.length > 1 ? ` ${i + 1}` : '', from = tr.at_close ? tr.signal_t : tr.entry_t, to = startOf(tr.exit_t) ?? tr.exit_t;
    segments.push({ key: `entry${i}`, title: `Entry${n}`, color: '#60a5fa', style: 0, from, to, value: tr.entry });
    if (tr.stop != null) segments.push({ key: `sl${i}`, title: `SL${n}`, color: '#ef5350', style: 0, from, to, value: tr.stop });
    if (tr.t1 != null) segments.push({ key: `t1${i}`, title: `Target 1${n}`, color: '#86efac', style: 2, from, to, value: tr.t1 });
    if (tr.t2 != null) segments.push({ key: `t2${i}`, title: `Target 2${n}`, color: '#4ade80', style: 2, from, to, value: tr.t2 });
    if (tr.target != null) segments.push({ key: `tp${i}`, title: tr.t2 != null ? `Target 3${n}` : tr.t1 != null ? `Target 2${n}` : `Target${n}`, color: '#22c55e', style: 0, from, to, value: tr.target });
    if (tr.exit_stop != null && Math.abs(tr.exit_stop - tr.stop) > 1e-6) segments.push({ key: `ts${i}`, title: `Last stop${n}`, color: '#f59e0b', style: 2, from, to, value: tr.exit_stop });
    if (tr.breakout_t != null && tr.breakout_t !== tr.signal_t)
      markers.push({ time: startOf(tr.breakout_t), position: ce ? 'belowBar' : 'aboveBar', shape: 'circle', color: '#a78bfa', text: 'Breakout' });
    markers.push({ time: startOf(tr.signal_t), position: ce ? 'belowBar' : 'aboveBar', shape: ce ? 'arrowUp' : 'arrowDown', color: ce ? '#22c55e' : '#ef5350', text: `${tradeSide(tr)} signal${n}` });
    markers.push({ time: from, position: ce ? 'belowBar' : 'aboveBar', shape: 'square', color: '#60a5fa', text: `Entry ${fmt(tr.entry)}` });
    const sign = tr.points >= 0 ? '+' : '';
    markers.push({ time: to, position: ce ? 'aboveBar' : 'belowBar', shape: 'square', color: tr.points >= 0 ? '#22c55e' : '#ef5350', text: `${tr.why} ${sign}${fmt(tr.points)} pts` });
  });
  const trendlines = trades.filter(tr => tr.line).map(tr => {          // [t1, price1, t2, price2], carried on to the signal candle
    const [t1, p1, t2, p2] = tr.line, part = candles.filter(c => c.t >= t1 && c.t <= tr.signal_t), n = part.findIndex(c => c.t === t2);
    return n > 0 ? part.map((c, i) => ({ time: c.t, value: p1 + (p2 - p1) * i / n })) : [];
  }).filter(l => l.length);
  return { segments, trendlines, markers: markers.filter(m => m.time != null).sort((a, b) => a.time - b.time) };   // a time before the first candle: no marker
}

/** Why a saved setting cannot run live, or null (5-minute candles, no sector check). */
export function liveProblem(s) {
  if (!s || typeof s !== 'object') return 'Pick a saved setting.';
  if (+s.tf && ![1, 3, 5, 15, 60].includes(+s.tf)) return `uses ${s.tf}-minute candles (live needs 1, 3, 5, 15 or 60)`;
  if (s.sectors && s.sectors !== 'off') return 'uses the sector check (live needs it off)';
  return null;
}
