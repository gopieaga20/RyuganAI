'use strict';
/* Backtest page for the strategies (backend/cpr_backtest.py runs them).
   Pick a symbol and dates; the server pulls 5-minute candles from Angel, simulates each day and this page polls for the result. */
import { CONFIG } from './config.js';
import { DOM } from './dom-utils.js';
import { createSymbolPicker } from './symbol-picker.js';
import { OWN_NAMES, OWN_SETTINGS, S8_SETTINGS, isOwn, SLTP_DEFAULTS, sltpText, formProblem, DISTANCE_KEYS, convertDistance, inUnit, progressPct, elapsedText, istDate, coverText, CHART_DISTANCES, tradeSide, SR_SETTINGS, SMC_SETTINGS, LIQ_SETTINGS, EMA_SETTINGS, VWMA_SETTINGS, FIB_SETTINGS, DOC_SETTINGS, DOC_NAMES, docConditions, volumeText, isSr, isDoc, liveProblem } from './backtest-utils.js';
import { ContractPicker } from './backtest-options.js';
import { contractTitle } from './chain-utils.js';
import { BacktestChart } from './backtest-chart.js';

export { formProblem };
const SLTP_IDS = { ce_atr: 'cbt-ce-atr', ce_mult: 'cbt-ce-mult', ce_close: 'cbt-ce-close', ce_htf: 'cbt-ce-htf', ce_htf_tf: 'cbt-ce-htf-tf', ce_htf_len: 'cbt-ce-htf-len', ce_adx: 'cbt-ce-adx', ce_adx_min: 'cbt-ce-adx-min', ce_adx_len: 'cbt-ce-adx-len', ce_filter: 'cbt-ce-filter', ce_filter_len: 'cbt-ce-filter-len', ce_stop: 'cbt-ce-stop', ce_sl: 'cbt-ce-sl', ce_tp1: 'cbt-ce-tp1', ce_tp2: 'cbt-ce-tp2', ce_tp3: 'cbt-ce-tp3', ce_book: 'cbt-ce-book', ce_be: 'cbt-ce-be', ce_flip: 'cbt-ce-flip', ce_wm: 'cbt-ce-wm', ce_wide: 'cbt-ce-wide', ce_conf: 'cbt-ce-conf', ce_conf_pct: 'cbt-ce-conf-pct', ce_conf_at: 'cbt-ce-conf-at', ce_conf_wait: 'cbt-ce-conf-wait', ce_near: 'cbt-ce-near', ce_near_atr: 'cbt-ce-near-atr', ce_near_by: 'cbt-ce-near-by', ce_near_wait: 'cbt-ce-near-wait', ce_wm_tol: 'cbt-ce-wm-tol', ce_wm_height: 'cbt-ce-wm-height', ce_wm_wait: 'cbt-ce-wm-wait', ce_wm_recent: 'cbt-ce-wm-recent', own_max_away: 'cbt-own-max-away', own_retest: 'cbt-own-retest', own_skip_shapes: 'cbt-own-skip-shapes', own_break: 'cbt-own-break', own_vol: 'cbt-own-vol', own_sr_near: 'cbt-own-sr-near', own_colour: 'cbt-own-colour', own_body: 'cbt-own-body', own_reverse: 'cbt-own-reverse', own_buffer: 'cbt-own-buffer', own_inside: 'cbt-own-inside', own_pa_entry: 'cbt-own-pa-entry', own_pa_exit: 'cbt-own-pa-exit', own_trail: 'cbt-own-trail', own_half: 'cbt-own-half', fib_leg: 'cbt-fib-leg', fib_buffer: 'cbt-fib-buffer', fib_near_on: 'cbt-fib-near-on', fib_near: 'cbt-fib-near', fib_one_side: 'cbt-fib-one-side', doc_sd: 'cbt-doc-sd', doc_swing: 'cbt-doc-swing', doc_trail: 'cbt-doc-trail', doc_half: 'cbt-doc-half', doc_flip: 'cbt-doc-flip', doc_max_stop: 'cbt-doc-max-stop', doc_near: 'cbt-doc-near', vwma_buffer: 'cbt-vwma-buffer', ema_buffer: 'cbt-ema-buffer', liq_entry: 'cbt-liq-entry', liq_gap: 'cbt-liq-gap', liq_buffer: 'cbt-liq-buffer', liq_wait: 'cbt-liq-wait', liq_mss: 'cbt-liq-mss', liq_vwap: 'cbt-liq-vwap', liq_gap_open: 'cbt-liq-gapopen', smc_entry: 'cbt-smc-entry', smc_buffer: 'cbt-smc-buffer', sr_rules: 'cbt-sr-rules', sr_skip: 'cbt-sr-skip', sr_room: 'cbt-sr-room', sr_fixed: 'cbt-sr-fixed', sr_floor: 'cbt-sr-floor', sr_target_r: 'cbt-sr-targetr', unit: 'cbt-unit', stop_mode: 'cbt-stop-mode', buffer: 'cbt-buffer', min_risk: 'cbt-min-risk', max_risk: 'cbt-max-risk', stop_pts: 'cbt-stop-pts',
  target_mode: 'cbt-target-mode', target_pts: 'cbt-target-pts', target_rr: 'cbt-target-rr', target_min: 'cbt-target-min', room_min: 'cbt-room',
  trail_mode: 'cbt-trail-mode', trail_trigger: 'cbt-trail-trigger', trail_gap: 'cbt-trail-gap', reject_on: 'cbt-reject-on', reject_near: 'cbt-reject-near',
  entry: 'cbt-entry', rej_wick: 'cbt-rej-wick', rej_wait: 'cbt-rej-wait', max_trades: 'cbt-max-trades', candle: 'cbt-candle', vwap_entry: 'cbt-vwap-entry', vwap_stop: 'cbt-vwap-stop', vwap_pullback: 'cbt-vwap-pullback', cpr_side: 'cbt-cpr-side', last_signal: 'cbt-last', sectors: 'cbt-sectors',
  early_cross: 'cbt-early-cross', early_chop: 'cbt-early-chop', early_flat: 'cbt-early-flat', early_reverse: 'cbt-early-reverse',
  late_move: 'cbt-late-move', rules_move: 'cbt-rules-move', rules_early: 'cbt-rules-early', rules_break: 'cbt-rules-break', rules_hammer: 'cbt-rules-hammer',
  rules_move_on: 'cbt-rules-move-on', rules_early_on: 'cbt-rules-early-on', rules_break_on: 'cbt-rules-break-on', rules_hammer_on: 'cbt-rules-hammer-on', near_on: 'cbt-near-on', near_pts: 'cbt-near-pts', first_entry: 'cbt-first', simple_gap: 'cbt-simple-gap',
  swing_on: 'cbt-swing-on', r2_on: 'cbt-r2-on', r2_pts: 'cbt-r2-pts', flat_on: 'cbt-flat-on', flat_near: 'cbt-flat-near', flat_move: 'cbt-flat-move', trend_swing: 'cbt-trend-swing' };
const getField = (k, id) => typeof SLTP_DEFAULTS[k] === 'boolean' ? $(id).checked : typeof SLTP_DEFAULTS[k] === 'string' ? $(id).value : +$(id).value;
const setField = (id, v) => { if ($(id).type === 'checkbox') $(id).checked = !!v; else $(id).value = v; };

const $ = id => document.getElementById(id);
const base = () => CONFIG.PROXY_BASE || '';
export const PRESET = [['NIFTY 50', 'Nifty 50', true], ['BANK NIFTY', 'Bank Nifty'], ['SENSEX', 'Sensex'], ['RELIANCE', 'Reliance'], ['HDFCBANK', 'HDFC Bank'], ['ICICIBANK', 'ICICI Bank'],
  ['INFY', 'Infosys'], ['TCS', 'TCS'], ['SBIN', 'SBI'], ['AXISBANK', 'Axis Bank'], ['ITC', 'ITC'], ['LT', 'L&T'], ['BHARTIARTL', 'Bharti Airtel']];
let last = null, page = 1, timer = null, wired = false, shown = -1;   // shown: index in last.trades of the trade on the chart
const PAGE = 100;
const REF = 25000;                                            // a price is not known yet: convert as at Nifty 25,000
let view = 'stocks', onChart = false;                         // the tab, and whether the strategy runs on an option's own chart
const results = { stocks: null, options: null }, dates = {}, kept = {};     // per tab: its last result and dates; per kind of chart: its settings
const tabOf = r => (r.params.option_mode ? 'options' : 'stocks');
const rupees = v => (v < 0 ? '-₹' : '₹') + Math.abs(Math.round(v)).toLocaleString('en-IN');
const num = (v, d = 2) => (Number.isFinite(+v) ? (+v).toLocaleString('en-IN', { minimumFractionDigits: d, maximumFractionDigits: d }) : '--');
const cls = v => (v > 0 ? 'up' : v < 0 ? 'down' : '');

export const SECTOR_CHIPS = [['Financials', 'Financials (HDFC Bank, ICICI, Kotak, Axis, SBI)', true], ['IT', 'IT (Infosys, TCS)', true], ['Energy', 'Energy (Reliance)', true],
  ['Telecom', 'Telecom (Airtel)'], ['Infra', 'Infra (L&T)'], ['FMCG', 'FMCG (ITC, HUL)'], ['Auto', 'Auto (Maruti, M&M)'], ['Pharma', 'Pharma (Sun Pharma)']];
function sectorChips() {
  $('cbt-sector-list').innerHTML = SECTOR_CHIPS.map(([v, l, on]) => `<label class="bt-chip"><input type="checkbox" value="${v}"${on ? ' checked' : ''}> ${DOM.esc(l)}</label>`).join('');
}
function range(days) {
  $('cbt-to').value = istDate(Date.now()); $('cbt-from').value = istDate(Date.now() - days * 86400000);
  for (const b of document.querySelectorAll('#cbt-quick [data-days]')) b.classList.toggle('active', +b.dataset.days === days);
}
function sltp() {
  const o = {};
  for (const [k, id] of Object.entries(SLTP_IDS)) o[k] = getField(k, id);
  return o;
}
/** The strategy sheet's conditions as tick boxes under Entry rules and Stop-loss; what differs from the sheet is kept in the hidden cbt-doc-flip. */
function showConditions() {
  const list = docConditions($('cbt-strategy').value, $('cbt-doc-flip').value);
  for (const section of ['entry', 'stop']) {
    $(`cbt-cond-${section}`).replaceChildren(...list.filter(x => x.section === section).map(x => {
      const row = document.createElement('div'), label = document.createElement('label'), box = document.createElement('input');
      row.className = 'fg'; box.type = 'checkbox'; box.checked = x.on; box.disabled = x.locked;
      box.onchange = () => {
        const changed = new Set($('cbt-doc-flip').value.split(',').filter(Boolean));
        if (box.checked === x.def) changed.delete(x.id); else changed.add(x.id);
        $('cbt-doc-flip').value = [...changed].join(',');
      };
      label.append(box, ` ${x.label}`);
      if (x.locked) label.title = 'The entry itself: it cannot be switched off';
      row.append(label);
      return row;
    }));
  }
}
function showSltp() {
  const s = $('cbt-stop-mode').value, t = $('cbt-target-mode').value;
  for (const e of document.querySelectorAll('.cbt-sweep')) e.style.display = s === 'sweep' ? '' : 'none';
  for (const e of document.querySelectorAll('.cbt-fixed')) e.style.display = s === 'points' ? '' : 'none';
  for (const e of document.querySelectorAll('.cbt-t-points')) e.style.display = t === 'points' || t === 'sr' || t === 'turn' ? '' : 'none';
  for (const e of document.querySelectorAll('.cbt-t-rr')) e.style.display = t === 'rr' ? '' : 'none';
  for (const e of document.querySelectorAll('.cbt-t-sr')) e.style.display = t === 'sr' || t === 'turn' ? '' : 'none';
  for (const e of document.querySelectorAll('.cbt-t-rule')) e.style.display = t === 'rule' ? '' : 'none';
  const tr = $('cbt-trail-mode').value;
  for (const e of document.querySelectorAll('.cbt-trail')) e.style.display = tr !== 'none' ? '' : 'none';
  for (const e of document.querySelectorAll('.cbt-trail-gap')) e.style.display = tr === 'trail' ? '' : 'none';
  for (const e of document.querySelectorAll('.cbt-sect')) e.style.display = $('cbt-sectors').value !== 'off' ? '' : 'none';
  const ab = $('cbt-strategy').value === 'cpr_vwap_ab';              // the entry & hammer rules with A and B always on
  const strat = ab ? 'cpr_vwap_rules' : $('cbt-strategy').value;
  const vw = $('cbt-strategy').value !== 'cpr';                      // the entry modes and the colour option are for the CPR sweep only
  for (const e of document.querySelectorAll('.cbt-cprside')) e.style.display = ['cpr_vwap', 'cpr_vwap_late', 'cpr_vwap_rules'].includes(strat) ? '' : 'none';
  for (const e of document.querySelectorAll('.cbt-rules')) e.style.display = strat === 'cpr_vwap_rules' ? '' : 'none';
  for (const r of ['move', 'early', 'break', 'hammer']) $(`cbt-rules-${r}`).disabled = !$(`cbt-rules-${r}-on`).checked;       // an off rule keeps its number but ignores it
  for (const e of document.querySelectorAll('.cbt-near')) e.style.display = ['cpr_vwap', 'cpr_vwap_late', 'cpr_vwap_rules'].includes(strat) ? '' : 'none';
  $('cbt-near-pts').disabled = !$('cbt-near-on').checked;
  $('cbt-fib-near').disabled = !$('cbt-fib-near-on').checked;
  $('cbt-reject-near').disabled = !$('cbt-reject-on').checked;
  for (const id of ['cbt-r2-on', 'cbt-flat-on']) $(id).style.display = ab ? 'none' : '';      // no switch to show when the strategy has them always on
  $('cbt-r2-pts').disabled = !ab && !$('cbt-r2-on').checked;
  for (const id of ['cbt-flat-near', 'cbt-flat-move']) $(id).disabled = !ab && !$('cbt-flat-on').checked;
  for (const e of document.querySelectorAll('.cbt-late')) e.style.display = $('cbt-strategy').value === 'cpr_vwap_late' ? '' : 'none';
  $('cbt-entry').disabled = vw; $('cbt-candle').disabled = vw;
  $('cbt-stop-mode').querySelector('option[value=vwap]').disabled = !vw;
  const early = $('cbt-strategy').value === 'vwap_early';           // the early cross has its own options instead of the VWAP entry ones
  const trend = $('cbt-strategy').value === 'vwap_trendline';       // the breakout itself is the entry: only the swing size
  for (const e of document.querySelectorAll('.cbt-trend')) e.style.display = trend ? '' : 'none';
  const simple = $('cbt-strategy').value === 'vwap_simple';          // breakout + follow-through: only the wait and the CPR gap
  for (const e of document.querySelectorAll('.cbt-simple')) e.style.display = simple ? '' : 'none';
  for (const e of document.querySelectorAll('.cbt-vwap')) e.style.display = vw && !early && !simple && !trend && !isSr($('cbt-strategy').value) && !['smc', 'liq', 'ema', 'vwma', 'fib'].includes($('cbt-strategy').value) && !isDoc($('cbt-strategy').value) ? '' : 'none';
  for (const e of document.querySelectorAll('.cbt-early')) e.style.display = early ? '' : 'none';
  for (const e of document.querySelectorAll('.cbt-vstop')) e.style.display = s === 'vwap' ? '' : 'none';
  const sr = isSr($('cbt-strategy').value);                          // its two rules: no entry options of the other strategies
  const stockSr = $('cbt-strategy').value === 'vwap_sr_stock';
  for (const e of document.querySelectorAll('.cbt-sr')) e.style.display = sr ? '' : 'none';
  for (const e of document.querySelectorAll('.cbt-sr-stock')) e.style.display = stockSr ? '' : 'none';
  if (stockSr) $('cbt-sr-rules').closest('.fg').style.display = 'none';       // Rule 1 only
  const smc = $('cbt-strategy').value === 'smc';
  for (const e of document.querySelectorAll('.cbt-smc')) e.style.display = smc ? '' : 'none';
  const liq = $('cbt-strategy').value === 'liq', ema = $('cbt-strategy').value === 'ema', vwma = $('cbt-strategy').value === 'vwma', fib = $('cbt-strategy').value === 'fib';
  const mine = isOwn($('cbt-strategy').value), ce = $('cbt-strategy').value === 'r_ce';
  for (const e of document.querySelectorAll('.cbt-ce')) e.style.display = ce ? '' : 'none';
  const doc = isDoc($('cbt-strategy').value), dk = doc ? $('cbt-strategy').value.slice(4, -3) : '';
  for (const e of document.querySelectorAll('.cbt-liq')) e.style.display = liq ? '' : 'none';
  for (const [id, own] of [['cbt-stop-mode', sr || smc || liq || ema || vwma || fib || doc || mine], ['cbt-target-mode', sr || liq || fib || doc || mine]]) { const o = $(id).querySelector('option[value=rule]'); o.hidden = o.disabled = !own; }
  for (const id of ['cbt-r2-pts', 'cbt-flat-near', 'cbt-flat-move', 'cbt-room']) $(id).closest('.fg').style.display = sr ? 'none' : '';
  const ve = $('cbt-vwap-entry').value, en = early || trend || sr || smc || liq || ema || vwma || fib || doc || mine ? 'signal' : simple ? 'structure' : vw ? (ve === 'hl' ? 'structure' : 'rejection') : $('cbt-entry').value;   // the VWAP rules use the wait (and the wick)
  for (const e of document.querySelectorAll('.cbt-rej')) e.style.display = en === 'rejection' ? '' : 'none';
  for (const e of document.querySelectorAll('.cbt-rej-wait')) e.style.display = en !== 'signal' ? '' : 'none';
  showEma(ema, vwma || fib || doc);
  showDocTarget(doc || mine);
  const only = ema || vwma || fib || doc || mine;                                // these have their own stop, or fixed points
  for (const v of ['sweep', 'vwap']) { const o = $('cbt-stop-mode').querySelector(`option[value=${v}]`); o.hidden = only; if (v === 'sweep' || only) o.disabled = only; }
  $('cbt-stop-mode').querySelector('option[value=rule]').textContent = sr ? "The rule's own (Rule 1: VWAP, Rule 2: HH1 / LL1)" : "The strategy's own stop";
  showConditions();
  for (const e of document.querySelectorAll('.bt-settings .bt-grid > .fg, .bt-settings .bt-grid > .cbt-doc'))
    { const id = e.querySelector('[id]')?.id; e.classList.toggle('own-hide', ce ? !(/^cbt-ce-/.test(id) || CE_KEEP.has(id) || (OWN_KEEP.has(id) && !/^cbt-own-/.test(id))) : mine && (!OWN_KEEP.has(id) || (id === 'cbt-own-trail' && $('cbt-strategy').value === 'r_smc') || ((id === 'cbt-own-skip-shapes' || id === 'cbt-own-max-away') && $('cbt-strategy').value !== 'r_cpr') || (id === 'cbt-own-retest' && !['r_cpr', 'r_pivot', 'r_orbx'].includes($('cbt-strategy').value)) || (id === 'cbt-own-break' && !['r_cpr', 'r_pivot'].includes($('cbt-strategy').value)) || ((id === 'cbt-own-vol' || id === 'cbt-own-sr-near' || id === 'cbt-own-colour') && $('cbt-strategy').value !== 'r_orb') || (id === 'cbt-own-body' && $('cbt-strategy').value !== 'r_pivot') || (id === 'cbt-own-pa-entry' && $('cbt-strategy').value === 'r_orb') || ((id === 'cbt-own-buffer' || id === 'cbt-own-inside') && $('cbt-strategy').value !== 'r_orbx'))); }
  $('cbt-own-retest').closest('label').querySelector('span').textContent = $('cbt-strategy').value === 'r_orbx' ? 'Breakout: wait for a retracement, enter on its candle\'s high / low' : 'Wait for retracement';
  const half = $('cbt-own-half').closest('label').querySelector('span');
  half.textContent = $('cbt-strategy').value === 'r_orbx' ? 'Half at 1R, the rest to 2R' : 'Half at R1 / S1, the rest to R2 / S2';
  for (const e of document.querySelectorAll('.cbt-own')) e.style.display = mine && !ce ? '' : 'none';
  for (const [cls, on] of [['cbt-doc', doc], ['cbt-doc-fib', dk === 'fibpb' || dk === 'failfib'], ['cbt-doc-band', dk === 'band' || dk === 'brej'], ['cbt-doc-brej', dk === 'brej'], ['cbt-doc-near', dk === 'e9v' || dk === 'brej']]) for (const e of document.querySelectorAll(`.${cls}`)) e.style.display = on ? '' : 'none';
}
/** The strategy sheet's strategies: their own targets, or fixed points from the entry. */
function showDocTarget(doc) {
  const t = $('cbt-target-mode'), rule = t.querySelector('option[value=rule]');
  rule.textContent = doc ? "The strategy's own target" : '15-minute support / resistance, or fixed points (strategy)';
  const s1 = ['r_cpr', 'r_pivot', 'r_orb', 'r_cprorb', 'r_levels', 'r_orbx'].includes($('cbt-strategy').value), lock = t.querySelector('option[value=lock]');       // fixed points + the strategy's target: S1, S2, S4 and S5
  lock.hidden = lock.disabled = !s1;
  if (!s1 && t.value === 'lock') t.value = 'rule';
  if (!doc) return;
  t.closest('.fg').style.display = '';
  for (const o of t.options) o.hidden = o.disabled = !(['rule', 'points'].includes(o.value) || (s1 && o.value === 'lock'));
  for (const e of document.querySelectorAll('.cbt-t-points')) e.style.display = t.value === 'points' || t.value === 'lock' ? '' : 'none';
}
function showUnit() {
  const pct = $('cbt-unit').value === 'pct';
  for (const e of document.querySelectorAll('.cbt-u')) e.textContent = pct ? '%' : 'pts';
}
let unitNow = null;
async function changeUnit() {                            // keep the same distances: convert what is in the boxes
  const to = $('cbt-unit').value, from = unitNow;
  unitNow = to; showUnit();
  if (onChart || !from || from === to) return;
  await priceReady;
  for (const k of DISTANCE_KEYS) $(SLTP_IDS[k]).value = convertDistance(+$(SLTP_IDS[k]).value || 0, to, boxPrice || REF);
}
/** A setting in points written for Nifty (saved earlier, or the option chart's defaults): exact points there, the same share of the price elsewhere. */
function pageUnit(s) {
  if (s.unit !== 'pts') return s;
  if (onChart || symbol() === 'NIFTY 50') return { ...s, unit: 'own' };
  return { ...inUnit(s, 'pct'), unit: 'pct' };
}
/** Settings written in Nifty points, in the page's unit for the symbol picked. */
function distances(points) {
  if (onChart) return points;
  const pct = inUnit(points, 'pct');
  if ($('cbt-unit').value === 'pct') return pct;
  return Object.fromEntries(Object.entries(pct).map(([k, v]) => [k, DISTANCE_KEYS.includes(k) ? convertDistance(v, 'own', boxPrice || REF) : v]));
}

/* ───────────── the symbol and its price ───────────── */
let picker = null, price = null, boxPrice = null, priceReady = Promise.resolve();   // boxPrice: what the boxes' own points were worked out at
const symbol = () => picker?.value() || 'NIFTY 50';
function priceHint() {
  const e = $('cbt-price-hint');
  if (onChart) e.textContent = '';
  else if (price) e.textContent = `${symbol()} is at ${num(price, 0)}: 0.1% = ${num(price / 1000, price < 10000 ? 2 : 0)} points.`;
  else e.textContent = `The price of ${symbol()} is not known yet.`;
}
/** Read the picked symbol's latest price. rescale: own points keep their share of the price (not for a saved setting, whose numbers are this symbol's). */
function newSymbol(rescale) {
  const sym = symbol();
  price = null;
  if (!rescale) boxPrice = null;
  priceHint();
  priceReady = fetch(`${base()}/api/cpr/price?symbol=${encodeURIComponent(sym)}`).then(r => (r.ok ? r.json() : null)).catch(() => null).then(d => {
    if (sym !== symbol()) return;                        // another one was picked meanwhile
    price = d?.price || null;
    if (price && boxPrice && !onChart && $('cbt-unit').value === 'own')
      for (const k of DISTANCE_KEYS) $(SLTP_IDS[k]).value = +((+$(SLTP_IDS[k]).value || 0) * price / boxPrice).toFixed(1);
    if (price) boxPrice = price;
    priceHint();
  });
}
const loadStocks = async () => {
  const r = await fetch(`${base()}/api/stocks`);
  if (!r.ok) throw new Error('stock list');
  return (await r.json()).stocks || [];
};
function applySltp(settings) {
  const s = pageUnit(settings);
  for (const [k, id] of Object.entries(SLTP_IDS)) if (s[k] !== undefined) setField(id, s[k]);
  unitNow = $('cbt-unit').value; showSltp(); showUnit();
}
/** Show the tab and mode picked: its own sections, dates, settings and last result. */
function showView(next) {
  if (next !== view) {
    dates[view] = [$('cbt-from').value, $('cbt-to').value];
    view = next;
    if (dates[view]) { [$('cbt-from').value, $('cbt-to').value] = dates[view]; for (const b of document.querySelectorAll('#cbt-quick [data-days]')) b.classList.remove('active'); }
    else range(30);
  }
  const options = view === 'options', chart = options && $('cbt-opt-mode').value === 'chart';
  for (const b of document.querySelectorAll('#cbt-tabs button')) { b.classList.toggle('on', b.dataset.view === view); b.setAttribute('aria-selected', b.dataset.view === view); }
  const show = (sel, on) => { for (const e of document.querySelectorAll(sel)) e.style.display = on ? '' : 'none'; };
  show('.cbt-tab-stocks', !options); show('.cbt-tab-options', options); show('.cbt-m-premium', options && !chart); show('.cbt-m-chart', chart); show('.cbt-not-chart', !chart);
  for (const b of document.querySelectorAll('#cbt-quick [data-days]')) b.style.display = options && +b.dataset.days > 90 ? 'none' : '';
  const trend = $('cbt-strategy').querySelector('option[value=vwap_trendline]');      // offered on the Option chain tab only
  trend.hidden = trend.disabled = !options;
  if (!options && $('cbt-strategy').value === 'vwap_trendline') { $('cbt-strategy').value = 'vwap'; showSltp(); }
  if (options) $('cbt-tf').value = optionTf();
  $('cbt-tf').disabled = options;
  if (chart !== onChart) {                                    // premium points and prices of the stock are different things: each keeps its own
    kept[onChart] = sltp();
    onChart = chart;
    applySltp(kept[chart] || { ...sltp(), ...CHART_DISTANCES });
  }
  $('cbt-sectors').disabled = chart;
  $('cbt-unit').querySelector('option[value=pct]').textContent = chart ? '% of the premium' : '% of price';
  $('cbt-unit').querySelector('option[value=own]').textContent = chart ? 'Premium points' : 'Points of the selected symbol';
  priceHint();
  if (chart) ContractPicker.open(PRESET.map(p => p[0]));
  last = results[view]; page = 1;
  if (last) render(); else $('cbt-out').style.display = 'none';
}
function resetSltp() {                                   // the live rules, shown in the unit picked
  if (onChart) { applySltp({ ...SLTP_DEFAULTS, ...CHART_DISTANCES }); return; }
  const v = distances(SLTP_DEFAULTS);
  for (const [k, id] of Object.entries(SLTP_IDS)) if (k !== 'unit') setField(id, v[k]);
  if ($('cbt-strategy').value !== 'cpr') setField('cbt-stop-mode', 'vwap');     // as when the strategy is picked from the list
  srSettings(); showSltp(); showUnit();
}
let wasS8 = false;
let wasSr = false, wasSmc = false;                      // wasSmc: a strategy with its own stop (Smart Money Concepts, order block + FVG + liquidity)
const OWN = { smc: SMC_SETTINGS, liq: LIQ_SETTINGS, ema: EMA_SETTINGS, vwma: VWMA_SETTINGS, fib: FIB_SETTINGS, ...Object.fromEntries(Object.keys(DOC_NAMES).map(k => [k, DOC_SETTINGS])), ...Object.fromEntries(Object.keys(OWN_NAMES).map(k => [k, k === 'r_ce' ? S8_SETTINGS : OWN_SETTINGS])) };
const CE_KEEP = new Set(['cbt-first', 'cbt-last', 'cbt-max-trades']);        // S8 shows these too
const OWN_KEEP = new Set(['cbt-unit', 'cbt-preset', 'cbt-preset-load', 'cbt-max-open', 'cbt-preset-save', 'cbt-opt-mode', 'cbt-opt-exits', 'cbt-opt-offset', 'cbt-opt-und', 'cbt-opt-expiry', 'cbt-opt-strike', 'cbt-opt-side',
  'cbt-strategy', 'cbt-from', 'cbt-to', 'cbt-tf', 'cbt-quick', 'cbt-spread', 'cbt-lots', 'cbt-lot-qty', 'cbt-stop-mode', 'cbt-stop-pts', 'cbt-target-mode', 'cbt-target-pts', 'cbt-own-max-away', 'cbt-own-retest', 'cbt-own-skip-shapes', 'cbt-own-break', 'cbt-own-vol', 'cbt-own-sr-near', 'cbt-own-colour', 'cbt-own-body', 'cbt-own-reverse', 'cbt-own-buffer', 'cbt-own-inside', 'cbt-own-pa-entry', 'cbt-own-pa-exit', 'cbt-own-trail', 'cbt-own-half']);
let wasEma = false;
/** EMA 9/21, EMA 9 + VWMA 20 and the Fibonacci extension have only their own rules: none of the other strategies' entry, filter or stop options. EMA 9/21 has
    its three targets; the other two have their own exits (`fixed`), so there is no target to pick. */
function showEma(ema, fixed) {
  for (const e of document.querySelectorAll('.cbt-ema')) e.style.display = ema ? '' : 'none';
  for (const key of ['vwma', 'fib']) for (const e of document.querySelectorAll(`.cbt-${key}`)) e.style.display = $('cbt-strategy').value === key ? '' : 'none';
  $('cbt-target-mode').closest('.fg').style.display = fixed ? 'none' : '';
  if (fixed) for (const e of document.querySelectorAll('.cbt-t-points, .cbt-t-rr, .cbt-t-sr, .cbt-t-rule')) e.style.display = 'none';
  for (const o of $('cbt-target-mode').options) {
    const own = o.value === 'cross' || o.value === 'reject';
    if (ema) o.hidden = o.disabled = !(own || o.value === 'points');
    else if (own) o.hidden = o.disabled = true;
    else if (wasEma && o.value !== 'rule') o.hidden = o.disabled = false;
  }
  const own = ema || fixed;
  if (!own && !wasEma) return;
  const group = id => $(id).closest('.fg');
  for (const id of ['cbt-entry', 'cbt-candle', 'cbt-sectors', 'cbt-r2-pts', 'cbt-flat-near', 'cbt-flat-move', 'cbt-room', 'cbt-trail-mode']) group(id).style.display = own || (isSr($('cbt-strategy').value) && /r2|flat|room/.test(id)) ? 'none' : '';
  group('cbt-reject-near').style.display = fixed || (ema && $('cbt-target-mode').value !== 'reject') ? 'none' : '';
  $('cbt-reject-on').style.display = ema ? 'none' : '';
  group('cbt-reject-near').querySelector('span').firstChild.textContent = ema ? 'Rejected near resistance / support, within (' : 'Exit when rejected near resistance / support, within (';
  if (ema) $('cbt-reject-near').disabled = false;
  wasEma = own;
}
/** The Option chain tab's candles: 1-minute for VWAP + support / resistance, else 5-minute. */
const optionTf = () => isSr($('cbt-strategy').value) ? '1' : '5';
/** Picking VWAP + support / resistance sets its own stop, target, trades a day and last time; leaving it puts the usual ones back. */
function srSettings() {
  const sr = isSr($('cbt-strategy').value), s8 = $('cbt-strategy').value === 'r_ce';
  if (wasS8 && !s8) setField('cbt-first', '09:30');                  // S8's own start
  wasS8 = s8;
  if (wasSmc && !OWN[$('cbt-strategy').value] && !sr) {              // leaving one of them: the usual settings again
    setField('cbt-stop-mode', $('cbt-strategy').value !== 'cpr' ? 'vwap' : 'sweep'); setField('cbt-target-mode', SLTP_DEFAULTS.target_mode);
    setField('cbt-max-trades', SLTP_DEFAULTS.max_trades); setField('cbt-room', SLTP_DEFAULTS.room_min);
  }
  wasSmc = !!OWN[$('cbt-strategy').value];
  if (wasSmc) for (const [k, v] of Object.entries(distances(OWN[$('cbt-strategy').value]))) setField(SLTP_IDS[k], v);
  if (wasSmc) $('cbt-tf').value = '5';
  if (sr) {
    for (const [k, v] of Object.entries(distances(SR_SETTINGS))) setField(SLTP_IDS[k], v);
    $('cbt-opt-exits').value = 'strategy';
    $('cbt-tf').value = '1';                                          // the strategy's candles
  } else if (wasSr && !wasSmc) {
    const vw = $('cbt-strategy').value !== 'cpr';
    setField('cbt-stop-mode', vw ? 'vwap' : 'sweep'); setField('cbt-target-mode', SLTP_DEFAULTS.target_mode);
    setField('cbt-max-trades', SLTP_DEFAULTS.max_trades); setField('cbt-last', SLTP_DEFAULTS.last_signal);
    $('cbt-opt-exits').value = 'option_day';
    $('cbt-tf').value = '5';
  }
  wasSr = sr;
}
function say(t, bad = false) { const e = $('cbt-msg'); e.textContent = t; e.style.color = bad ? 'var(--down)' : ''; }

/** Everything on the page except the dates (what a saved setting keeps). */
function formState() {
  return { symbols: [symbol()], spread_pct: +$('cbt-spread').value || 0, ...sltp(),
    lots: +$('cbt-lots').value, lot_qty: +$('cbt-lot-qty').value, tf: +$('cbt-tf').value, strategy: $('cbt-strategy').value,
    sector_list: [...document.querySelectorAll('#cbt-sector-list input:checked')].map(i => i.value) };
}
/** Put a saved setting back on the page (fields it does not have keep their value). */
function applyState(s) {
  if (s.symbols?.length) { picker.set(s.symbols[0]); newSymbol(false); }        // one symbol a run: an older saved list starts with its first
  if (Array.isArray(s.sector_list)) for (const i of document.querySelectorAll('#cbt-sector-list input')) i.checked = s.sector_list.includes(i.value);
  const put = (id, v) => { if (v !== undefined && v !== null && $(id)) setField(id, v); };
  put('cbt-spread', s.spread_pct); put('cbt-lots', s.lots); put('cbt-lot-qty', s.lot_qty); put('cbt-tf', s.tf); put('cbt-strategy', s.strategy);
  const t = pageUnit(s);
  for (const [k, id] of Object.entries(SLTP_IDS)) put(id, t[k]);                 // the unit too: the numbers were saved in that unit
  put('cbt-reject-on', !!s.reject_on);                                          // a setting saved without it had no such exit
  unitNow = $('cbt-unit').value;
  wasSr = isSr($('cbt-strategy').value);
  showSltp(); showUnit();
}
let presets = [];
let current = '';                                  // the saved setting on the page (loaded or last saved): what "Save" replaces
/** The setting approved for auto paper-trading and Telegram (backend/strategy_live.py). */
async function showApproved() {
  try {
    const d = await (await fetch(`${base()}/api/strategy`, { cache: 'no-store' })).json();
    const on = (d.strategies || []).filter(s => s.approved);
    $('cbt-approved').textContent = on.length ? `Approved (${on.length}): ${on.map(s => s.name + (s.auto ? '' : ' (stocks: Telegram only)')).join(', ')}` : 'Nothing approved';
    $('cbt-unapprove').style.display = on.length ? '' : 'none';
    if (d.max_open !== undefined && document.activeElement !== $('cbt-max-open')) $('cbt-max-open').value = d.max_open;
  } catch { $('cbt-approved').textContent = ''; }
}
async function saveMaxOpen() {
  const n = Math.round(+$('cbt-max-open').value);
  if (!(n >= 1 && n <= 10)) return presetMsg('Auto trades open at once: a whole number from 1 to 10.', true);
  try {
    const r = await fetch(`${base()}/api/strategy/limits`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ max_open: n }) });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(typeof j.detail === 'string' ? j.detail : 'Could not change it');
    presetMsg(`Up to ${n} auto strategy positions open at once.`);
  } catch (e) { presetMsg(e.message, true); }
}
async function strategyCall(body) {
  const r = await fetch(`${base()}/api/strategy/enable`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof j.detail === 'string' ? j.detail : 'Could not change it');
  return j;
}
async function approvePreset() {
  const p = presets.find(x => x.name === $('cbt-preset').value);
  if (!p) return presetMsg('Save these settings first, pick them in "Saved settings", then Approve.', true);
  const bad = liveProblem(p.settings);
  if (bad) return presetMsg(`Cannot approve "${p.name}": it ${bad}.`, true);
  try {
    const d = await strategyCall({ enabled: true, preset: p.name, approve: true });
    const tg = { on: `Telegram signals on for ${d.symbols} symbols.`, off: 'Telegram is OFF: switch alerts on under Paper Trade > Settings.', 'not set up': 'Telegram is not set up on this server.' }[d.telegram];
    const stock = p.settings?.strategy === 'vwap_sr_stock';
    presetMsg(`Approved "${p.name}" as saved${(d.strategies || []).length > 1 ? ` (${d.strategies.length} strategies running: ${d.strategies.join(', ')})` : ''}. ${stock ? 'It is for stocks: Telegram signals only, no auto trade.' : 'Auto paper-trading is on (Nifty, virtual money).'} ${tg} Approve again after changing it.`, d.telegram !== 'on');
  } catch (e) { presetMsg(e.message, true); }
  showApproved();
}
async function removeApproval() {
  const picked = $('cbt-preset').value;
  try {
    const d = await (await fetch(`${base()}/api/strategy`, { cache: 'no-store' })).json();
    const one = (d.strategies || []).some(s => s.name === picked);          // the one picked in "Saved settings" if it is running, else all of them
    const left = await strategyCall(one ? { enabled: false, preset: picked } : { enabled: false });
    presetMsg(one ? `Approval of "${picked}" removed.${left.enabled ? ` Still running: ${left.strategies.join(', ')}.` : ' No strategy trades until you apply one.'}` : 'All approvals removed. No strategy trades until you apply one.');
  } catch (e) { presetMsg(e.message, true); }
  showApproved();
}
function presetMsg(t, bad = false) { const e = $('cbt-preset-msg'); e.textContent = t; e.style.color = bad ? 'var(--down)' : ''; }
function showPresets(pick) {
  $('cbt-preset').innerHTML = presets.length ? presets.map(p => `<option value="${DOM.esc(p.name)}">${DOM.esc(p.name)}${p.saved ? ' · ' + DOM.esc(p.saved) : ''}</option>`).join('')
    : '<option value="">(none saved)</option>';
  if (pick) $('cbt-preset').value = pick;
}
async function presetCall(method, path = '', body) {
  const r = await fetch(`${base()}/api/cpr/presets${path}`, { method, headers: body ? { 'Content-Type': 'application/json' } : {}, body: body ? JSON.stringify(body) : undefined });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(Array.isArray(d.detail) ? d.detail.map(x => x.msg).join('; ') : d.detail || `HTTP ${r.status}`);
  presets = d.presets || [];
  if (d.hidden) hideStrategies(d.hidden);
}
/** Strategies deleted on the Indicator page are not offered. A saved setting that uses one still loads. */
function hideStrategies(removed) {
  for (const o of $('cbt-strategy').querySelectorAll('option')) if (o.value !== 'vwap_trendline' && o.value !== 'cpr') o.hidden = o.disabled = removed.includes(o.value);
  for (const g of $('cbt-strategy').querySelectorAll('optgroup')) g.hidden = [...g.children].every(o => o.hidden);
}
async function loadPresets() {
  const picked = $('cbt-preset').value;
  try {
    await presetCall('GET');
    showPresets(presets.some(p => p.name === picked) ? picked : undefined);
    if (!presets.some(p => p.name === current)) current = '';
  } catch (e) { presetMsg('Saved settings unavailable: ' + e.message, true); }
}
/** "Save": asks whether to replace the setting on the page or to save a new one. */
function askSave() {
  if (onChart) { presetMsg('These distances are option premiums: save settings from the Stocks tab.', true); return; }
  $('cbt-save-over').hidden = !current;
  $('cbt-save-over').textContent = `Save (replace "${current}")`;
  DOM.setText('cbt-save-what', current ? `"${current}" is loaded. Replace it, or save these settings under a new name.` : 'Give these settings a name.');
  DOM.setText('cbt-save-msg', '');
  $('cbt-preset-name').value = '';
  $('cbt-save-dlg').showModal();
}
async function savePreset(name) {
  try {
    await presetCall('PUT', '', { name, settings: formState() });
    current = name;
    showPresets(name);
    $('cbt-save-dlg').close();
    presetMsg(`Saved "${name}".`);
  } catch (e) { DOM.setText('cbt-save-msg', 'Could not save: ' + e.message); }
}
function saveAs(e) {
  e.preventDefault();
  const name = $('cbt-preset-name').value.trim();
  if (!name) { DOM.setText('cbt-save-msg', 'Type a name.'); return; }
  if (presets.some(p => p.name === name) && !confirm(`"${name}" is already saved. Replace it?`)) return;
  savePreset(name);
}
function loadPreset() {
  const p = presets.find(x => x.name === $('cbt-preset').value);
  if (!p) { presetMsg('Nothing saved yet.', true); return; }
  if (p.settings?.strategy === 'vwap_trendline' && view !== 'options') showView('options');
  const premiums = onChart ? Object.fromEntries(Object.keys(CHART_DISTANCES).map(k => [k, sltp()[k]]).filter(([k]) => !k.endsWith('_mode'))) : null;
  applyState(p.settings || {});
  current = p.name;
  if (premiums) applySltp(premiums);
  if (view === 'options') $('cbt-tf').value = optionTf();
  presetMsg(`Loaded "${p.name}".${premiums ? ' The distances stay in premium points.' : ''} Pick the dates and run.`);
}
async function deletePreset() {
  const name = $('cbt-preset').value;
  if (!name) return;
  if (!confirm(`Delete the saved settings "${name}"?`)) return;
  try { await presetCall('DELETE', '/' + encodeURIComponent(name)); showPresets(); presetMsg(`Deleted "${name}".`); }
  catch (e) { presetMsg('Could not delete: ' + e.message, true); }
}

async function run() {
  const body = { ...formState(), start: $('cbt-from').value, end: $('cbt-to').value };
  let err = null;
  if (view === 'options') {
    Object.assign(body, { option_mode: $('cbt-opt-mode').value, exit_levels: $('cbt-opt-exits').value, strike_offset: +$('cbt-opt-offset').value, tf: +optionTf() });
    if (onChart) {
      Object.assign(body, { symbols: [], sectors: 'off', contracts: ContractPicker.contracts() });
      if (!body.contracts.length) err = 'Pick a contract (underlying, expiry and strike) first.';
    }
  }
  const byDay = body.exit_levels === 'option_day';                 // the stop / target boxes are not used: do not fail the run on them
  err ||= formProblem({ ...body, ...(onChart ? { symbols: body.contracts } : {}), ...(byDay && onChart ? { stop_mode: 'day', target_mode: 'day', trail_mode: 'none' } : {}) });
  if (err) { say(err, true); return; }
  try {
    const r = await fetch(`${base()}/api/cpr/backtest`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(Array.isArray(d.detail) ? d.detail.map(x => x.msg).join('; ') : d.detail || `HTTP ${r.status}`);
    $('cbt-run').disabled = true; say('Started…'); loading('', Date.now()); poll();
  } catch (e) { say('Could not start: ' + e.message, true); }
}

let loadFrom = 0, loadTimer = null;
/** Show the loading bar. It fills by symbols done when there are several; with one (no steps to count) it sweeps. `from`: when the run began. */
function loading(progress, from) {
  if (from) loadFrom = from;
  loadFrom ||= Date.now();
  const pct = progressPct(progress), bar = $('cbt-bar');
  $('cbt-load').style.display = '';
  bar.classList.toggle('sweep', pct === null);
  $('cbt-bar-fill').style.width = pct === null ? '' : `${pct}%`;
  if (pct === null) bar.removeAttribute('aria-valuenow'); else bar.setAttribute('aria-valuenow', pct);
  const tick = () => { $('cbt-load-time').textContent = elapsedText((Date.now() - loadFrom) / 1000); };
  tick();
  loadTimer ||= setInterval(tick, 1000);
}
function loaded() {
  clearInterval(loadTimer); loadTimer = null; loadFrom = 0;
  $('cbt-load').style.display = 'none';
}

async function poll() {
  clearTimeout(timer);
  try {
    const j = await fetch(`${base()}/api/cpr/backtest/status`, { cache: 'no-store' }).then(r => r.json());
    if (j.running) { say(j.progress || 'Running…'); loading(j.progress, j.started ? j.started * 1000 : 0); timer = setTimeout(poll, 2000); return; }
    $('cbt-run').disabled = false; loaded();
    if (j.error) { say('Backtest failed: ' + j.error, true); return; }
    if (j.result) {
      const tab = tabOf(j.result);
      results[tab] = j.result;
      if (tab === view) { last = j.result; page = 1; render(); }
      say(`Done: ${j.result.summary.n} trades${tab === view ? '' : ` (on the ${tab === 'options' ? 'Option chain' : 'Stocks'} tab)`}.` + (j.result.missing.length ? ` No candles for ${j.result.missing.join(', ')}.` : ''));
    }
  } catch (e) { $('cbt-run').disabled = false; loaded(); say('Lost the server: ' + e.message, true); }
}

function table(rows, head) {
  return `<table class="dtbl"><thead><tr><th>${head}</th><th>Trades</th><th>Win</th><th>Avg points</th><th>Avg %</th><th>Option P&amp;L</th><th>Avg / trade</th></tr></thead><tbody>${rows.map(x =>
    `<tr><td>${DOM.esc(contractTitle(x.key))}</td><td>${x.n}</td><td>${num(x.win, 0)}%</td><td class="${cls(x.avg_points)}">${num(x.avg_points)}</td><td class="${cls(x.avg_pct)}">${num(x.avg_pct, 3)}%</td>
      <td class="${cls(x.pnl)}">${rupees(x.pnl)}</td><td class="${cls(x.avg)}">${rupees(x.avg)}</td></tr>`).join('')}</tbody></table>`;
}

function render() {
  const r = last, s = r.summary, p = r.params;
  $('cbt-out').style.display = '';
  const lots = p.lots || 1, sizes = Object.entries(p.lot_sizes || {}).map(([s, l]) => `${s} ${l}`).join(', ');
  const lotText = `${lots} lot${lots > 1 ? 's' : ''} a trade${sizes ? ` (lot size ${sizes}${p.lot_qty ? ', set by hand' : ''})` : ''}`;
  const tf = p.tf && p.tf !== 5 ? (p.tf === 60 ? '1-hour' : `${p.tf}-minute`) + ' candles' : '5-minute candles';
  const mode = p.option_mode || '', o = r.options || {};
  const off = p.strike_offset, strike = !off ? 'at-the-money strike' : `${Math.abs(off)} strike${Math.abs(off) > 1 ? 's' : ''} ${off > 0 ? 'out of' : 'in'} the money`;
  const on = mode === 'chart' ? `on the option's chart: ${p.contracts.map(contractTitle).join(', ')}` : `${p.symbols.join(', ')}${mode ? ` · real premiums, ${strike}` : ''}`;
  DOM.setText('cbt-what', `${{ ...OWN_NAMES, ...DOC_NAMES, vwap: 'VWAP cross', cpr_vwap: 'CPR + VWAP', cpr_vwap_late: 'CPR + VWAP + no late entry', cpr_vwap_rules: 'CPR + VWAP + entry & hammer rules', vwap_early: 'VWAP early cross', vwap_simple: 'VWAP breakout (simple)', vwap_trendline: 'VWAP + Trendline breakout', cpr_vwap_ab: 'CPR + VWAP + rules + A & B', vwap_sr: 'VWAP + support / resistance', vwap_sr_cpr: 'VWAP + support / resistance + CPR check', vwap_sr_stock: 'VWAP + support / resistance for stocks', smc: 'Smart Money Concepts + VWAP', liq: 'Order block + FVG + Liquidity', ema: 'EMA 9/21', vwma: 'EMA 9 + VWMA 20', fib: 'Fibonacci extension' }[p.strategy] || 'CPR sweep'} · ${on} · ${p.start} to ${p.end} · ${tf} · spread ${p.spread_pct}% · ${lotText} · ${p.stop_mode ? sltpText(p.exit_levels === 'option_day' && mode ? { ...p, stop_mode: 'day', target_mode: 'day', trail_mode: 'none' } : p) : ''}`);
  DOM.setText('cbt-eq-lots', `${lots} lot${lots > 1 ? 's' : ''}`);
  const card = (l, v, c = '', sub = '') => `<div class="stat-card"><div class="sc-l">${l}</div><div class="sc-v ${c}">${v}</div>${sub ? `<div class="sc-s">${sub}</div>` : ''}</div>`;
  $('cbt-cards').innerHTML = [
    card('Trades', s.n, '', `${s.stops} stopped · ${s.trails ? s.trails + ' trailed out · ' : ''}${s.targets || 0} at target · ${s.squareoffs} at 15:15`), card('Win rate', num(s.win, 1) + '%'),
    card(mode === 'chart' ? 'Avg premium move' : 'Avg move', num(s.avg_points) + ' pts', cls(s.avg_points), num(s.avg_pct, 3) + (mode === 'chart' ? '% of premium' : '% of price')),
    card(`Option P&L (${p.lots || 1} lot${(p.lots || 1) > 1 ? 's' : ''} each)`, rupees(s.pnl), cls(s.pnl), !mode ? 'modelled premium' : mode === 'chart' || p.exit_levels === 'option_day' ? 'real option prices' : `real option prices · model said ${rupees(o.model_pnl)}`), card('Avg per trade', rupees(s.avg), cls(s.avg)),
    card('Profit factor', s.pf == null ? '∞' : num(s.pf)), card('Max drawdown', rupees(s.max_dd), 'down'), card('Sharpe (days traded)', s.sharpe == null ? '--' : num(s.sharpe)),
  ].join('');
  const covers = !mode ? '' : `Option prices exist only for listed contracts${o.from ? `: ${mode === 'chart' ? 'the days tested start on' : 'the first priced trade is on'} ${o.from}` : ''}. ${o.unpriced ? `${o.unpriced} trade${o.unpriced > 1 ? 's' : ''} had no option price and ${o.unpriced > 1 ? 'are' : 'is'} left out. ` : ''}${o.no_levels ? `${o.no_levels} not taken: no day low below the option's entry price. ` : ''}${o.overlap ? `${o.overlap} signal${o.overlap > 1 ? 's' : ''} skipped while an option trade was open. ` : ''}`;
  DOM.setText('cbt-verdict', coverText(p.data_to, r.trades) + volumeText(p.volume_from, p.start) + covers + (s.n < 30 ? 'Too few trades to judge.' : s.avg <= 0 ? 'Loses money on this data after costs.' : 'Profitable on this data. Check other periods before trusting it: the rules were picked from many versions.'));
  $('cbt-sym').innerHTML = table(r.by_symbol, 'Symbol');
  $('cbt-side').innerHTML = (r.by_rule?.length ? table(r.by_rule, 'Rule') : '') + table(r.by_side, 'Side') + table(r.by_exit, 'Exit');
  $('cbt-month').innerHTML = table([...r.by_month].reverse(), 'Month');
  equity(); trades();
  shown = -1;
  const latest = p.data_to ? istDate(p.data_to * 1000) : null;
  if (latest && !r.trades.some(t => t.day === latest)) chartDay(p.symbols[0], latest);      // the newest day had no trade: still show it
  else chartTrade(r.trades.length - 1);                              // the newest trade
}

function equity() {
  const cv = $('cbt-eq'); if (!cv || !last) return;
  const tr = [...last.trades].sort((a, b) => a.exit_t - b.exit_t), w = cv.clientWidth || 800, h = 200, dpr = window.devicePixelRatio || 1;
  cv.width = w * dpr; cv.height = h * dpr; cv.style.height = h + 'px';
  const g = cv.getContext('2d'); g.scale(dpr, dpr); g.clearRect(0, 0, w, h);
  if (tr.length < 2) return;
  let e = 0; const pts = [0, ...tr.map(t => (e += t.pnl))];
  const lo = Math.min(0, ...pts), hi = Math.max(0, ...pts), y = v => h - 14 - (v - lo) / ((hi - lo) || 1) * (h - 28), x = k => 8 + k / (pts.length - 1) * (w - 16);
  const css = getComputedStyle(document.documentElement);
  g.strokeStyle = css.getPropertyValue('--line') || '#555'; g.setLineDash([4, 4]); g.beginPath(); g.moveTo(8, y(0)); g.lineTo(w - 8, y(0)); g.stroke(); g.setLineDash([]);
  g.strokeStyle = e >= 0 ? (css.getPropertyValue('--up') || '#1a9e5c') : (css.getPropertyValue('--down') || '#d64545'); g.lineWidth = 2; g.beginPath();
  pts.forEach((v, k) => (k ? g.lineTo(x(k), y(v)) : g.moveTo(x(k), y(v)))); g.stroke();
  g.fillStyle = css.getPropertyValue('--tx-2') || '#999'; g.font = '11px sans-serif'; g.fillText(rupees(hi), 10, 12); g.fillText(rupees(lo), 10, h - 3);
}

function trades() {
  const all = [...last.trades].reverse(), pages = Math.max(1, Math.ceil(all.length / PAGE));
  page = Math.min(Math.max(1, page), pages);
  const tm = s => new Date(s * 1000).toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata', hour: '2-digit', minute: '2-digit', hour12: false });
  $('cbt-trades').innerHTML = all.slice((page - 1) * PAGE, page * PAGE).map(t => `<tr data-k="${last.trades.indexOf(t)}" class="${last.trades.indexOf(t) === shown ? 'row-on' : ''}" style="cursor:pointer" title="Show on the chart"><td>${t.day}</td><td>${DOM.esc(contractTitle(t.sym))}${t.contract ? `<div class="sc-s">${t.contract === t.sym ? '' : `${DOM.esc(contractTitle(t.contract))} · `}₹${num(t.entry_prem)} → ₹${num(t.exit_prem)}${t.opt_stop != null ? ` · stop ₹${num(t.opt_stop)}, target ${t.opt_target == null ? 'none' : `₹${num(t.opt_target)}`}` : ''}</div>` : ''}</td>
    <td class="${tradeSide(t) === 'CE' ? 'up' : 'down'}">BUY ${tradeSide(t)}${t.rule ? `<div class="sc-s">Rule ${t.rule}</div>` : ''}</td><td>${tm(t.entry_t)}</td><td>${num(t.entry)}</td><td>${t.stop == null ? '--' : num(t.stop)}</td><td>${t.target == null ? '--' : num(t.target)}</td><td>${t.exit_stop == null ? '--' : num(t.exit_stop)}</td>
    <td>${tm(t.exit_t)}</td><td>${num(t.exit)}</td><td>${DOM.esc(t.why)}</td><td class="${cls(t.points)}">${num(t.points)}</td><td class="${cls(t.pnl)}">${rupees(t.pnl)}</td></tr>`).join('')
    || '<tr><td colspan="13" class="empty-cell">No trades</td></tr>';
  DOM.setText('cbt-page', `Page ${page} of ${pages} (newest first)`);
}

/** Show trade k of the run (with any other trades of that symbol and day) on the trade chart. */
/** A day with no trade on the chart. It sits after the last trade, so ◀ goes to that one. */
async function chartDay(sym, day) {
  const k = shown = last.trades.length;
  DOM.setText('cbt-ch-title', `${contractTitle(sym)} · ${day} · no trade`);
  for (const r of document.querySelectorAll('#cbt-trades tr[data-k]')) r.classList.remove('row-on');
  DOM.setText('cbt-ch-msg', 'Loading…');
  const err = await BacktestChart.show(sym, day, []).catch(e => String(e));
  if (shown === k) DOM.setText('cbt-ch-msg', err || `The newest day tested had no trade with these settings.${k ? ' ◀ shows the last trade.' : ''}`);
}

async function chartTrade(k, scroll = false) {
  if (!last || !last.trades.length) { DOM.setText('cbt-ch-title', ''); DOM.setText('cbt-ch-msg', 'No trades to show.'); return; }
  k = Math.min(Math.max(0, k), last.trades.length - 1);
  shown = k;
  const t = last.trades[k], same = last.trades.filter(x => x.sym === t.sym && x.day === t.day);
  const p = last.params, tf = p.tf && p.tf !== 5 ? (p.tf === 60 ? '1-hour' : `${p.tf}-minute`) : '5-minute';
  DOM.setText('cbt-ch-title', `${contractTitle(t.sym)} · ${t.day} · BUY ${tradeSide(t)} · ${t.why} ${t.points >= 0 ? '+' : ''}${num(t.points)} pts (${rupees(t.pnl)}) · ${tf} candles · trade ${k + 1} of ${last.trades.length}`);
  for (const r of document.querySelectorAll('#cbt-trades tr[data-k]')) r.classList.toggle('row-on', +r.dataset.k === k);
  if (scroll) $('cbt-chart-card').scrollIntoView({ behavior: 'smooth', block: 'start' });
  DOM.setText('cbt-ch-msg', 'Loading…');
  const err = await BacktestChart.show(t.sym, t.day, same, t).catch(e => String(e));
  if (shown === k) DOM.setText('cbt-ch-msg', err || `Entry ${num(t.entry)} · ${t.stop == null ? `option stop ₹${num(t.opt_stop)} · option target ${t.opt_target == null ? 'none' : `₹${num(t.opt_target)}`}` : `stop ${num(t.stop)} (${num(t.risk)} pts) · target ${t.target == null ? 'none' : num(t.target)}`}${t.exit_stop != null && t.exit_stop !== t.stop ? ` · last stop ${num(t.exit_stop)}` : ''} · exit ${num(t.exit)}${t.contract && t.contract !== t.sym ? ` · ${contractTitle(t.contract)} bought ₹${num(t.entry_prem)}, sold ₹${num(t.exit_prem)}` : ''}`);
}

function csv() {
  if (!last) return;
  const rows = [['day', 'symbol', 'side', 'entry_time', 'entry', 'stop', 'target', 'last_stop', 'exit_time', 'exit', 'exit_reason', 'points', 'pct', 'option_pnl', 'lot', 'lots', 'qty', ...(last.params.option_mode ? ['contract', 'entry_premium', 'exit_premium'] : [])]];
  for (const t of last.trades) rows.push([t.day, t.sym, tradeSide(t), new Date(t.entry_t * 1000).toISOString(), t.entry, t.stop, t.target ?? '', t.exit_stop ?? '', new Date(t.exit_t * 1000).toISOString(), t.exit, t.why, t.points, t.pct, t.pnl, t.lot, t.lots ?? 1, t.qty ?? t.lot, ...(t.contract ? [t.contract, t.entry_prem, t.exit_prem] : [])]);
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([rows.map(r => r.join(',')).join('\n')], { type: 'text/csv' }));
  a.download = `${last.params.option_mode ? 'option' : 'cpr'}_backtest_${last.params.start}_${last.params.end}.csv`; a.click(); URL.revokeObjectURL(a.href);
}

export function initBacktest() {
  if (wired) { if (last) equity(); loadPresets(); return; }       // the Indicator or Chart page may have changed them
  wired = true;
  picker = createSymbolPicker({ input: $('cbt-sym'), list: $('cbt-sym-list'), load: loadStocks, onPick: () => newSymbol(true), esc: v => DOM.esc(v) });
  sectorChips(); range(90);
  newSymbol(false);
  for (const b of document.querySelectorAll('#cbt-quick [data-days]')) b.onclick = () => range(+b.dataset.days);
  $('cbt-run').onclick = run;
  for (const b of document.querySelectorAll('#cbt-tabs button')) b.onclick = () => showView(b.dataset.view);
  $('cbt-opt-mode').onchange = () => showView(view);
  $('cbt-csv').onclick = csv;
  $('cbt-stop-mode').onchange = showSltp; $('cbt-target-mode').onchange = showSltp; $('cbt-trail-mode').onchange = showSltp; $('cbt-entry').onchange = showSltp; $('cbt-reset').onclick = () => { current = ''; resetSltp(); };
  $('cbt-unit').onchange = changeUnit;
  $('cbt-near-on').onchange = $('cbt-reject-on').onchange = $('cbt-fib-near-on').onchange = showSltp;
  $('cbt-r2-on').onchange = $('cbt-flat-on').onchange = showSltp;
  $('cbt-strategy').onchange = () => {                            // the VWAP strategy starts with its own stop, the CPR sweep with the sweep's
    const vw = $('cbt-strategy').value !== 'cpr';
    srSettings();
    if (vw && $('cbt-stop-mode').value === 'sweep') $('cbt-stop-mode').value = 'vwap';
    if (!vw && $('cbt-stop-mode').value === 'vwap') $('cbt-stop-mode').value = 'sweep';
    showSltp();
  };
  $('cbt-vwap-entry').onchange = showSltp;
  for (const r of ['move', 'early', 'break', 'hammer']) $(`cbt-rules-${r}-on`).onchange = showSltp;
  $('cbt-sectors').onchange = showSltp;
  $('cbt-approve').onclick = approvePreset; $('cbt-unapprove').onclick = removeApproval; $('cbt-max-open').onchange = saveMaxOpen; showApproved();
  $('cbt-preset-save').onclick = askSave; $('cbt-save-form').onsubmit = saveAs; $('cbt-save-over').onclick = () => savePreset(current); $('cbt-save-close').onclick = () => $('cbt-save-dlg').close();
  $('cbt-preset-load').onclick = loadPreset; $('cbt-preset-del').onclick = deletePreset;
  $('cbt-preset').ondblclick = loadPreset;
  loadPresets();
  $('cbt-unit').value = 'pct'; unitNow = 'pct'; resetSltp();          // % by default: the boxes start as the live rules (SLTP_DEFAULTS) in % of price
  showSltp();
  $('cbt-prev').onclick = () => { page--; trades(); };
  $('cbt-next').onclick = () => { page++; trades(); };
  $('cbt-ch-prev').onclick = () => chartTrade(shown - 1);
  $('cbt-ch-next').onclick = () => chartTrade(shown + 1);
  $('cbt-trades').addEventListener('click', e => { const r = e.target.closest('tr[data-k]'); if (r) chartTrade(+r.dataset.k, true); });
  window.addEventListener('resize', () => { if (last && $('tab-backtest')?.classList.contains('active')) equity(); });
  poll();                                                // a run started earlier (or on another tab) shows its result
}
