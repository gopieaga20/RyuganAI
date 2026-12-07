'use strict';
/* Backtest page for the installed strategy, the CPR sweep (backend/cpr_backtest.py runs it with the exact rules of backend/cpr_sweep.py).
   Pick symbols and dates; the server pulls 5-minute candles from Angel, simulates each day and this page polls for the result. */
import { CONFIG } from './config.js';
import { DOM } from './dom-utils.js';
import { SLTP_DEFAULTS, sltpText, formProblem, DISTANCE_KEYS, convertDistance, progressPct, elapsedText } from './backtest-utils.js';
import { BacktestChart } from './backtest-chart.js';

export { formProblem };
const SLTP_IDS = { unit: 'cbt-unit', stop_mode: 'cbt-stop-mode', buffer: 'cbt-buffer', min_risk: 'cbt-min-risk', max_risk: 'cbt-max-risk', stop_pts: 'cbt-stop-pts',
  target_mode: 'cbt-target-mode', target_pts: 'cbt-target-pts', target_rr: 'cbt-target-rr', target_min: 'cbt-target-min', room_min: 'cbt-room',
  trail_mode: 'cbt-trail-mode', trail_trigger: 'cbt-trail-trigger', trail_gap: 'cbt-trail-gap',
  entry: 'cbt-entry', rej_wick: 'cbt-rej-wick', rej_wait: 'cbt-rej-wait', max_trades: 'cbt-max-trades', candle: 'cbt-candle', vwap_entry: 'cbt-vwap-entry', vwap_stop: 'cbt-vwap-stop', vwap_pullback: 'cbt-vwap-pullback', cpr_side: 'cbt-cpr-side', last_signal: 'cbt-last', sectors: 'cbt-sectors',
  early_cross: 'cbt-early-cross', early_chop: 'cbt-early-chop', early_flat: 'cbt-early-flat', early_reverse: 'cbt-early-reverse',
  late_move: 'cbt-late-move', rules_move: 'cbt-rules-move', rules_early: 'cbt-rules-early', rules_break: 'cbt-rules-break', rules_hammer: 'cbt-rules-hammer',
  rules_move_on: 'cbt-rules-move-on', rules_early_on: 'cbt-rules-early-on', rules_break_on: 'cbt-rules-break-on', rules_hammer_on: 'cbt-rules-hammer-on', near_on: 'cbt-near-on', near_pts: 'cbt-near-pts', first_entry: 'cbt-first', simple_gap: 'cbt-simple-gap',
  r2_on: 'cbt-r2-on', r2_pts: 'cbt-r2-pts', flat_on: 'cbt-flat-on', flat_near: 'cbt-flat-near', flat_move: 'cbt-flat-move' };
const getField = (k, id) => typeof SLTP_DEFAULTS[k] === 'boolean' ? $(id).checked : typeof SLTP_DEFAULTS[k] === 'string' ? $(id).value : +$(id).value;
const setField = (id, v) => { if ($(id).type === 'checkbox') $(id).checked = !!v; else $(id).value = v; };

const $ = id => document.getElementById(id);
const base = () => CONFIG.PROXY_BASE || '';
export const PRESET = [['NIFTY 50', 'Nifty 50', true], ['BANK NIFTY', 'Bank Nifty'], ['RELIANCE', 'Reliance'], ['HDFCBANK', 'HDFC Bank'], ['ICICIBANK', 'ICICI Bank'],
  ['INFY', 'Infosys'], ['TCS', 'TCS'], ['SBIN', 'SBI'], ['AXISBANK', 'Axis Bank'], ['ITC', 'ITC'], ['LT', 'L&T'], ['BHARTIARTL', 'Bharti Airtel']];
let last = null, page = 1, timer = null, wired = false, shown = -1;   // shown: index in last.trades of the trade on the chart
const PAGE = 100;
const rupees = v => (v < 0 ? '-₹' : '₹') + Math.abs(Math.round(v)).toLocaleString('en-IN');
const num = (v, d = 2) => (Number.isFinite(+v) ? (+v).toLocaleString('en-IN', { minimumFractionDigits: d, maximumFractionDigits: d }) : '--');
const cls = v => (v > 0 ? 'up' : v < 0 ? 'down' : '');
const iso = d => d.toISOString().slice(0, 10);

function chips() {
  $('cbt-syms').innerHTML = PRESET.map(([v, l, on]) => `<label class="bt-chip"><input type="checkbox" value="${DOM.esc(v)}"${on ? ' checked' : ''}> ${DOM.esc(l)}</label>`).join('');
}
export const SECTOR_CHIPS = [['Financials', 'Financials (HDFC Bank, ICICI, Kotak, Axis, SBI)', true], ['IT', 'IT (Infosys, TCS)', true], ['Energy', 'Energy (Reliance)', true],
  ['Telecom', 'Telecom (Airtel)'], ['Infra', 'Infra (L&T)'], ['FMCG', 'FMCG (ITC, HUL)'], ['Auto', 'Auto (Maruti, M&M)'], ['Pharma', 'Pharma (Sun Pharma)']];
function sectorChips() {
  $('cbt-sector-list').innerHTML = SECTOR_CHIPS.map(([v, l, on]) => `<label class="bt-chip"><input type="checkbox" value="${v}"${on ? ' checked' : ''}> ${DOM.esc(l)}</label>`).join('');
}
function addSym() {
  const v = ($('cbt-add').value || '').trim().toUpperCase().replace(/\.NS$/, '');
  if (v && !document.querySelector(`#cbt-syms input[value="${CSS.escape(v)}"]`)) $('cbt-syms').insertAdjacentHTML('beforeend', `<label class="bt-chip"><input type="checkbox" value="${DOM.esc(v)}" checked> ${DOM.esc(v)}</label>`);
  $('cbt-add').value = '';
}
function range(days) {
  $('cbt-to').value = iso(new Date()); $('cbt-from').value = iso(new Date(Date.now() - days * 86400000));
  for (const b of document.querySelectorAll('#cbt-quick [data-days]')) b.classList.toggle('active', +b.dataset.days === days);
}
function sltp() {
  const o = {};
  for (const [k, id] of Object.entries(SLTP_IDS)) o[k] = getField(k, id);
  return o;
}
function showSltp() {
  const s = $('cbt-stop-mode').value, t = $('cbt-target-mode').value;
  for (const e of document.querySelectorAll('.cbt-sweep')) e.style.display = s === 'sweep' ? '' : 'none';
  for (const e of document.querySelectorAll('.cbt-fixed')) e.style.display = s === 'points' ? '' : 'none';
  for (const e of document.querySelectorAll('.cbt-t-points')) e.style.display = t === 'points' || t === 'sr' ? '' : 'none';
  for (const e of document.querySelectorAll('.cbt-t-rr')) e.style.display = t === 'rr' ? '' : 'none';
  for (const e of document.querySelectorAll('.cbt-t-sr')) e.style.display = t === 'sr' ? '' : 'none';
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
  for (const id of ['cbt-r2-on', 'cbt-flat-on']) $(id).style.display = ab ? 'none' : '';      // no switch to show when the strategy has them always on
  $('cbt-r2-pts').disabled = !ab && !$('cbt-r2-on').checked;
  for (const id of ['cbt-flat-near', 'cbt-flat-move']) $(id).disabled = !ab && !$('cbt-flat-on').checked;
  for (const e of document.querySelectorAll('.cbt-late')) e.style.display = $('cbt-strategy').value === 'cpr_vwap_late' ? '' : 'none';
  $('cbt-entry').disabled = vw; $('cbt-candle').disabled = vw;
  $('cbt-stop-mode').querySelector('option[value=vwap]').disabled = !vw;
  const early = $('cbt-strategy').value === 'vwap_early';           // the early cross has its own options instead of the VWAP entry ones
  const simple = $('cbt-strategy').value === 'vwap_simple';          // breakout + follow-through: only the wait and the CPR gap
  for (const e of document.querySelectorAll('.cbt-simple')) e.style.display = simple ? '' : 'none';
  for (const e of document.querySelectorAll('.cbt-vwap')) e.style.display = vw && !early && !simple ? '' : 'none';
  for (const e of document.querySelectorAll('.cbt-early')) e.style.display = early ? '' : 'none';
  for (const e of document.querySelectorAll('.cbt-vstop')) e.style.display = s === 'vwap' ? '' : 'none';
  const ve = $('cbt-vwap-entry').value, en = early ? 'signal' : simple ? 'structure' : vw ? (ve === 'hl' ? 'structure' : 'rejection') : $('cbt-entry').value;   // the VWAP rules use the wait (and the wick)
  for (const e of document.querySelectorAll('.cbt-rej')) e.style.display = en === 'rejection' ? '' : 'none';
  for (const e of document.querySelectorAll('.cbt-rej-wait')) e.style.display = en !== 'signal' ? '' : 'none';
}
function showUnit() {
  const pct = $('cbt-unit').value === 'pct';
  for (const e of document.querySelectorAll('.cbt-u')) e.textContent = pct ? '%' : 'pts';
}
let unitNow = null;
function changeUnit() {                                  // keep the same distances: convert what is in the boxes
  const to = $('cbt-unit').value;
  if (unitNow && unitNow !== to) for (const k of DISTANCE_KEYS) $(SLTP_IDS[k]).value = convertDistance(+$(SLTP_IDS[k]).value || 0, to);
  unitNow = to; showUnit();
}
function resetSltp() {                                   // the live rules, shown in the unit picked
  const to = $('cbt-unit').value;
  for (const [k, id] of Object.entries(SLTP_IDS)) if (k !== 'unit') setField(id, to === 'pct' && DISTANCE_KEYS.includes(k) ? convertDistance(SLTP_DEFAULTS[k], 'pct') : SLTP_DEFAULTS[k]);
  showSltp(); showUnit();
}
function say(t, bad = false) { const e = $('cbt-msg'); e.textContent = t; e.style.color = bad ? 'var(--down)' : ''; }

/** Everything on the page except the dates (what a saved setting keeps). */
function formState() {
  return { symbols: [...document.querySelectorAll('#cbt-syms input:checked')].map(i => i.value), spread_pct: +$('cbt-spread').value || 0, ...sltp(),
    lots: +$('cbt-lots').value, lot_qty: +$('cbt-lot-qty').value, tf: +$('cbt-tf').value, strategy: $('cbt-strategy').value,
    sector_list: [...document.querySelectorAll('#cbt-sector-list input:checked')].map(i => i.value) };
}
/** Put a saved setting back on the page (fields it does not have keep their value). */
function applyState(s) {
  if (Array.isArray(s.symbols)) {
    for (const v of s.symbols) if (!document.querySelector(`#cbt-syms input[value="${CSS.escape(v)}"]`))
      $('cbt-syms').insertAdjacentHTML('beforeend', `<label class="bt-chip"><input type="checkbox" value="${DOM.esc(v)}"> ${DOM.esc(v)}</label>`);
    for (const i of document.querySelectorAll('#cbt-syms input')) i.checked = s.symbols.includes(i.value);
  }
  if (Array.isArray(s.sector_list)) for (const i of document.querySelectorAll('#cbt-sector-list input')) i.checked = s.sector_list.includes(i.value);
  const put = (id, v) => { if (v !== undefined && v !== null && $(id)) setField(id, v); };
  put('cbt-spread', s.spread_pct); put('cbt-lots', s.lots); put('cbt-lot-qty', s.lot_qty); put('cbt-tf', s.tf); put('cbt-strategy', s.strategy);
  for (const [k, id] of Object.entries(SLTP_IDS)) put(id, s[k]);                 // the unit too: the numbers were saved in that unit
  unitNow = $('cbt-unit').value;
  showSltp(); showUnit();
}
let presets = [];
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
}
async function loadPresets() {
  try { await presetCall('GET'); showPresets(); } catch (e) { presetMsg('Saved settings unavailable: ' + e.message, true); }
}
async function savePreset() {
  const name = $('cbt-preset-name').value.trim();
  if (!name) { presetMsg('Type a name to save these settings.', true); return; }
  try { await presetCall('PUT', '', { name, settings: formState() }); showPresets(name); $('cbt-preset-name').value = ''; presetMsg(`Saved "${name}".`); }
  catch (e) { presetMsg('Could not save: ' + e.message, true); }
}
function loadPreset() {
  const p = presets.find(x => x.name === $('cbt-preset').value);
  if (!p) { presetMsg('Nothing saved yet.', true); return; }
  applyState(p.settings || {}); presetMsg(`Loaded "${p.name}". Pick the dates and run.`);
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
  const err = formProblem(body);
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
    if (j.result) { last = j.result; page = 1; render(); say(`Done: ${j.result.summary.n} trades.` + (j.result.missing.length ? ` No candles for ${j.result.missing.join(', ')}.` : '')); }
  } catch (e) { $('cbt-run').disabled = false; loaded(); say('Lost the server: ' + e.message, true); }
}

function table(rows, head) {
  return `<table class="dtbl"><thead><tr><th>${head}</th><th>Trades</th><th>Win</th><th>Avg points</th><th>Avg %</th><th>Option P&amp;L</th><th>Avg / trade</th></tr></thead><tbody>${rows.map(x =>
    `<tr><td>${DOM.esc(x.key)}</td><td>${x.n}</td><td>${num(x.win, 0)}%</td><td class="${cls(x.avg_points)}">${num(x.avg_points)}</td><td class="${cls(x.avg_pct)}">${num(x.avg_pct, 3)}%</td>
      <td class="${cls(x.pnl)}">${rupees(x.pnl)}</td><td class="${cls(x.avg)}">${rupees(x.avg)}</td></tr>`).join('')}</tbody></table>`;
}

function render() {
  const r = last, s = r.summary, p = r.params;
  $('cbt-out').style.display = '';
  const lots = p.lots || 1, sizes = Object.entries(p.lot_sizes || {}).map(([s, l]) => `${s} ${l}`).join(', ');
  const lotText = `${lots} lot${lots > 1 ? 's' : ''} a trade${sizes ? ` (lot size ${sizes}${p.lot_qty ? ', set by hand' : ''})` : ''}`;
  const tf = p.tf && p.tf !== 5 ? (p.tf === 60 ? '1-hour' : `${p.tf}-minute`) + ' candles' : '5-minute candles';
  DOM.setText('cbt-what', `${{ vwap: 'VWAP cross', cpr_vwap: 'CPR + VWAP', cpr_vwap_late: 'CPR + VWAP + no late entry', cpr_vwap_rules: 'CPR + VWAP + entry & hammer rules', vwap_early: 'VWAP early cross', vwap_simple: 'VWAP breakout (simple)', cpr_vwap_ab: 'CPR + VWAP + rules + A & B' }[p.strategy] || 'CPR sweep'} · ${p.symbols.join(', ')} · ${p.start} to ${p.end} · ${tf} · spread ${p.spread_pct}% · ${lotText} · ${p.stop_mode ? sltpText(p) : ''}`);
  DOM.setText('cbt-eq-lots', `${lots} lot${lots > 1 ? 's' : ''}`);
  const card = (l, v, c = '', sub = '') => `<div class="stat-card"><div class="sc-l">${l}</div><div class="sc-v ${c}">${v}</div>${sub ? `<div class="sc-s">${sub}</div>` : ''}</div>`;
  $('cbt-cards').innerHTML = [
    card('Trades', s.n, '', `${s.stops} stopped · ${s.trails ? s.trails + ' trailed out · ' : ''}${s.targets || 0} at target · ${s.squareoffs} at 15:15`), card('Win rate', num(s.win, 1) + '%'),
    card('Avg move', num(s.avg_points) + ' pts', cls(s.avg_points), num(s.avg_pct, 3) + '% of price'),
    card(`Option P&L (${p.lots || 1} lot${(p.lots || 1) > 1 ? 's' : ''} each)`, rupees(s.pnl), cls(s.pnl), 'modelled premium'), card('Avg per trade', rupees(s.avg), cls(s.avg)),
    card('Profit factor', s.pf == null ? '∞' : num(s.pf)), card('Max drawdown', rupees(s.max_dd), 'down'),
  ].join('');
  DOM.setText('cbt-verdict', s.n < 30 ? 'Too few trades to judge.' : s.avg <= 0 ? 'Loses money on this data after the modelled costs.' : 'Profitable on this data. Check other periods before trusting it: the rules were picked from many versions.');
  $('cbt-sym').innerHTML = table(r.by_symbol, 'Symbol');
  $('cbt-side').innerHTML = table(r.by_side, 'Side') + table(r.by_exit, 'Exit');
  $('cbt-month').innerHTML = table([...r.by_month].reverse(), 'Month');
  equity(); trades();
  shown = -1; chartTrade(r.trades.length - 1);                       // the newest trade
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
  $('cbt-trades').innerHTML = all.slice((page - 1) * PAGE, page * PAGE).map(t => `<tr data-k="${last.trades.indexOf(t)}" class="${last.trades.indexOf(t) === shown ? 'row-on' : ''}" style="cursor:pointer" title="Show on the chart"><td>${t.day}</td><td>${DOM.esc(t.sym)}</td>
    <td class="${t.dir > 0 ? 'up' : 'down'}">${t.dir > 0 ? 'BUY CE' : 'BUY PE'}</td><td>${tm(t.entry_t)}</td><td>${num(t.entry)}</td><td>${num(t.stop)}</td><td>${t.target == null ? '--' : num(t.target)}</td><td>${t.exit_stop == null ? '--' : num(t.exit_stop)}</td>
    <td>${tm(t.exit_t)}</td><td>${num(t.exit)}</td><td>${DOM.esc(t.why)}</td><td class="${cls(t.points)}">${num(t.points)}</td><td class="${cls(t.pnl)}">${rupees(t.pnl)}</td></tr>`).join('')
    || '<tr><td colspan="13" class="empty-cell">No trades</td></tr>';
  DOM.setText('cbt-page', `Page ${page} of ${pages} (newest first)`);
}

/** Show trade k of the run (with any other trades of that symbol and day) on the trade chart. */
async function chartTrade(k, scroll = false) {
  if (!last || !last.trades.length) { DOM.setText('cbt-ch-title', ''); DOM.setText('cbt-ch-msg', 'No trades to show.'); return; }
  k = Math.min(Math.max(0, k), last.trades.length - 1);
  shown = k;
  const t = last.trades[k], same = last.trades.filter(x => x.sym === t.sym && x.day === t.day);
  const p = last.params, tf = p.tf && p.tf !== 5 ? (p.tf === 60 ? '1-hour' : `${p.tf}-minute`) : '5-minute';
  DOM.setText('cbt-ch-title', `${t.sym} · ${t.day} · ${t.dir > 0 ? 'BUY CE' : 'BUY PE'} · ${t.why} ${t.points >= 0 ? '+' : ''}${num(t.points)} pts (${rupees(t.pnl)}) · ${tf} candles · trade ${k + 1} of ${last.trades.length}`);
  for (const r of document.querySelectorAll('#cbt-trades tr[data-k]')) r.classList.toggle('row-on', +r.dataset.k === k);
  if (scroll) $('cbt-chart-card').scrollIntoView({ behavior: 'smooth', block: 'start' });
  DOM.setText('cbt-ch-msg', 'Loading…');
  const err = await BacktestChart.show(t.sym, t.day, same).catch(e => String(e));
  if (shown === k) DOM.setText('cbt-ch-msg', err || `Entry ${num(t.entry)} · stop ${num(t.stop)} (${num(t.risk)} pts) · target ${t.target == null ? 'none' : num(t.target)}${t.exit_stop != null && t.exit_stop !== t.stop ? ` · last stop ${num(t.exit_stop)}` : ''} · exit ${num(t.exit)}`);
}

function csv() {
  if (!last) return;
  const rows = [['day', 'symbol', 'side', 'entry_time', 'entry', 'stop', 'target', 'last_stop', 'exit_time', 'exit', 'exit_reason', 'points', 'pct', 'option_pnl', 'lot', 'lots', 'qty']];
  for (const t of last.trades) rows.push([t.day, t.sym, t.dir > 0 ? 'CE' : 'PE', new Date(t.entry_t * 1000).toISOString(), t.entry, t.stop, t.target ?? '', t.exit_stop ?? '', new Date(t.exit_t * 1000).toISOString(), t.exit, t.why, t.points, t.pct, t.pnl, t.lot, t.lots ?? 1, t.qty ?? t.lot]);
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([rows.map(r => r.join(',')).join('\n')], { type: 'text/csv' }));
  a.download = `cpr_backtest_${last.params.start}_${last.params.end}.csv`; a.click(); URL.revokeObjectURL(a.href);
}

export function initBacktest() {
  if (wired) { if (last) equity(); return; }
  wired = true;
  chips(); sectorChips(); range(90);
  $('cbt-add-btn').onclick = addSym;
  $('cbt-add').addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); addSym(); } });
  for (const b of document.querySelectorAll('#cbt-quick [data-days]')) b.onclick = () => range(+b.dataset.days);
  $('cbt-run').onclick = run;
  $('cbt-csv').onclick = csv;
  $('cbt-stop-mode').onchange = showSltp; $('cbt-target-mode').onchange = showSltp; $('cbt-trail-mode').onchange = showSltp; $('cbt-entry').onchange = showSltp; $('cbt-reset').onclick = resetSltp;
  $('cbt-unit').onchange = changeUnit;
  $('cbt-near-on').onchange = showSltp;
  $('cbt-r2-on').onchange = $('cbt-flat-on').onchange = showSltp;
  $('cbt-strategy').onchange = () => {                            // the VWAP strategy starts with its own stop, the CPR sweep with the sweep's
    const vw = $('cbt-strategy').value !== 'cpr';
    if (vw && $('cbt-stop-mode').value === 'sweep') $('cbt-stop-mode').value = 'vwap';
    if (!vw && $('cbt-stop-mode').value === 'vwap') $('cbt-stop-mode').value = 'sweep';
    showSltp();
  };
  $('cbt-vwap-entry').onchange = showSltp;
  for (const r of ['move', 'early', 'break', 'hammer']) $(`cbt-rules-${r}-on`).onchange = showSltp;
  $('cbt-sectors').onchange = showSltp;
  $('cbt-preset-save').onclick = savePreset; $('cbt-preset-load').onclick = loadPreset; $('cbt-preset-del').onclick = deletePreset;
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
