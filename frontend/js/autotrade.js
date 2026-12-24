'use strict';
/* Paper Trade page: the automatic paper-trading switch, how trades are closed, how many may be open, and the Telegram alert settings.
 * All the work happens on the server (backend/autotrader.py, strategy_live.py, notify.py). */
import { CONFIG } from './config.js';
import { DOM } from './dom-utils.js';

const $ = id => document.getElementById(id);
const base = () => CONFIG.PROXY_BASE || '';
let timer = null, wired = false;

async function api(path, opts) {
  const res = await fetch(base() + path, { cache: 'no-store', ...opts });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(Array.isArray(body.detail) ? body.detail.map(d => d.msg).join('; ') : (body.detail || `HTTP ${res.status}`));
  return body;
}
const post = (path, body) => api(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });

function say(text, bad) { const el = $('at-msg'); if (el) { el.textContent = text; el.style.color = bad ? 'var(--down)' : ''; } }

export async function refreshAutoTrade() {
  let s;
  try { s = await api('/api/autotrade/status'); } catch (e) { DOM.setText('at-status', 'Auto-trading unavailable: ' + e.message); return; }
  const on = !!s.enabled;
  document.querySelectorAll('.at-toggle').forEach(el => { el.checked = on; });
  document.querySelectorAll('.at-state').forEach(el => { el.textContent = on ? 'ON' : 'OFF'; el.classList.toggle('on', on); });
  DOM.setText('at-status', `${on ? 'ON' : 'OFF'} · ${s.market_open ? 'market open' : 'market closed'} · ${s.open_auto_positions} open auto positions`);
  const exits = $('as-exits');
  if (exits && document.activeElement !== exits) exits.value = s.settings.exit_levels || 'option_day';
  try {
    const strat = await api('/api/strategy');
    const max = $('pt-max-open');
    if (max && document.activeElement !== max) max.value = strat.max_open;
  } catch { /* the field keeps its value */ }
}

async function toggle(on) {
  if (on && !confirm('Turn on auto paper-trading?\n\nThe server will place VIRTUAL option orders from the strategies applied on the Chart page. No broker is involved.\n\nA backtest result is not a promise: treat this as a forward test.')) {
    document.querySelectorAll('.at-toggle').forEach(el => { el.checked = false; }); return;
  }
  try { await post('/api/autotrade/enable', { enabled: on }); }
  catch (e) { say('Could not change the setting: ' + e.message, true); }
  refreshAutoTrade();
}

/* ───────────── which strategies did better ───────────── */
const fmt = (v, d = 0) => v == null ? '--' : v.toLocaleString('en-IN', { minimumFractionDigits: d, maximumFractionDigits: d });
const sign = (v, d) => v == null ? '--' : (v > 0 ? '+' : '') + fmt(v, d);
const tone = v => v == null || v === 0 ? '' : v > 0 ? 'var(--up)' : 'var(--down)';

export function perfRows(rows) {
  if (!rows.length) return '<tr><td colspan="11" class="muted">No signals in this period yet.</td></tr>';
  return rows.map(r => `<tr${r.few ? ' style="opacity:.6" title="Fewer than 10 decided signals: too few to tell"' : ''}><td>${DOM.esc(r.strategy)}</td><td>${r.signals}</td><td>${r.target}</td><td>${r.stop}</td><td>${r.other}</td><td>${r.pending}</td>`
    + `<td>${r.win_rate == null ? '--' : fmt(r.win_rate, 0) + '%'}</td><td style="color:${tone(r.avg_r)}">${sign(r.avg_r, 2)}</td><td style="color:${tone(r.net_r)}">${sign(r.net_r, 1)}</td>`
    + `<td>${r.paper_trades}</td><td style="color:${tone(r.paper_pnl)}">${r.paper_trades ? sign(r.paper_pnl, 0) : '--'}</td></tr>`).join('');
}

const PERF_COLUMNS = [['Strategy', 'strategy'], ['Signals', 'signals'], ['Target', 'target'], ['Stop', 'stop'], ['Other', 'other'], ['Open', 'pending'], ['Win %', 'win_rate'],
  ['Avg R', 'avg_r'], ['Net R', 'net_r'], ['Paper trades', 'paper_trades'], ['Paper P&L', 'paper_pnl']];
let perfShown = null;                                  // {rows, name} of the table on screen, for the download

export function perfCsv(rows) {
  const cell = v => {
    let s = v == null ? '' : String(v);
    if (typeof v === 'string' && /^[=+\-@]/.test(s)) s = "'" + s;                  // a spreadsheet must not run a cell
    return /[",\r\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  return [PERF_COLUMNS.map(c => c[0]), ...rows.map(r => PERF_COLUMNS.map(([, k]) => (k === 'paper_pnl' && !r.paper_trades ? null : r[k])))]
    .map(line => line.map(cell).join(',')).join('\r\n') + '\r\n';
}

function downloadPerformance() {
  if (!perfShown) return;
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob(['\ufeff' + perfCsv(perfShown.rows)], { type: 'text/csv;charset=utf-8' }));
  a.download = perfShown.name;
  a.click();
  URL.revokeObjectURL(a.href);
}

async function loadPerformance() {
  const body = $('perf-body');
  if (!body) return;
  perfShown = null;
  $('perf-download').disabled = true;
  try {
    const days = $('perf-days').value, symbol = $('perf-symbol').value;
    const q = new URLSearchParams({ days });
    if (symbol) q.set('symbol', symbol);
    const { rows } = await api('/api/research/performance?' + q);
    body.innerHTML = perfRows(rows);
    if (rows.length && days === $('perf-days').value && symbol === $('perf-symbol').value) {
      perfShown = { rows, name: `strategy-performance-${days}d${symbol ? '-' + symbol.toLowerCase() : ''}.csv` };
      $('perf-download').disabled = false;
    }
  } catch (e) { body.innerHTML = `<tr><td colspan="11" class="muted">Could not load: ${DOM.esc(e.message)}</td></tr>`; }
}

/* ───────────── Telegram alerts ───────────── */
const NF_KINDS = ['enabled', 'live_orders', 'live_exits', 'paper', 'positions', 'calls', 'screener', 'premarket', 'week52', 'trend', 'vwap_sr', 'approved', 'results', 'confluence', 'sector', 'indicators', 'movers'];

async function loadReports() {
  try {
    const { reports } = await api('/api/notify/reports');
    DOM.setText('nf-reports', 'Scheduled messages, last attempt:\n' + reports.map(r => `${r.label} (due ${r.due}): ${r.result ? `${r.day} ${r.at}, ${r.result}` : 'not attempted yet'}`).join('\n'));
  } catch (e) { DOM.setText('nf-reports', ''); }
}

async function loadAlerts() {
  loadReports();
  try {
    const c = await api('/api/notify/settings');
    NF_KINDS.forEach(k => { const el = $('nf-' + k); if (el) el.checked = !!c[k]; });
    $('nf-conf').value = c.call_min_confidence; $('nf-loss').value = c.loss_alert_pct; $('nf-near').value = c.near_pct;
    $('nf-warn').style.display = c.configured ? 'none' : '';
  } catch (e) { DOM.setText('nf-msg', 'Could not load: ' + e.message); }
}

async function saveAlerts() {
  const body = { call_min_confidence: parseFloat($('nf-conf').value) || 80, loss_alert_pct: parseFloat($('nf-loss').value) || 5, near_pct: parseFloat($('nf-near').value) || 80 };
  NF_KINDS.forEach(k => { body[k] = $('nf-' + k).checked; });
  try { await post('/api/notify/settings', body); DOM.setText('nf-msg', 'Saved.'); }
  catch (e) { DOM.setText('nf-msg', e.message); }
}

async function testAlert() {
  DOM.setText('nf-msg', 'Sending…');
  try { const r = await post('/api/notify/test', {}); DOM.setText('nf-msg', r.detail); }
  catch (e) { DOM.setText('nf-msg', e.message); }
}

async function premarketReport(e, send) {
  e.preventDefault();
  const box = $('pm-text');
  DOM.setText('nf-msg', send ? 'Building and sending the report…' : 'Building the report…');
  try {
    const r = send ? await post('/api/premarket/send', {}) : await api('/api/premarket/preview');
    box.textContent = r.text; box.style.display = '';
    DOM.setText('nf-msg', send ? 'Pre-market report sent to Telegram.' : 'Preview below (nothing was sent).');
  } catch (err) { DOM.setText('nf-msg', err.message); }
}

export function initAutoTrade() {
  if (wired) return;
  wired = true;
  document.querySelectorAll('.at-toggle').forEach(el => el.addEventListener('change', e => toggle(e.target.checked)));
  $('as-exits')?.addEventListener('change', async e => {
    try { await post('/api/autotrade/settings', { exit_levels: e.target.value }); say('Saved. Open positions keep the levels they were opened with.'); }
    catch (err) { say('Not saved: ' + err.message, true); }
  });
  $('pt-max-open')?.addEventListener('change', async e => {
    try { await post('/api/strategy/limits', { max_open: Math.round(+e.target.value) }); say('Saved.'); }
    catch (err) { say('Not saved: ' + err.message, true); }
  });
  $('perf-days')?.addEventListener('change', loadPerformance);
  $('perf-symbol')?.addEventListener('change', loadPerformance);
  $('perf-download')?.addEventListener('click', downloadPerformance);
  loadPerformance();
  $('pm-preview')?.addEventListener('click', e => premarketReport(e, false));
  $('pm-send')?.addEventListener('click', e => premarketReport(e, true));
  $('nf-save')?.addEventListener('click', saveAlerts);
  $('nf-test')?.addEventListener('click', testAlert);
  loadAlerts();
  refreshAutoTrade();
  if (!timer) timer = setInterval(() => { if (!document.hidden) refreshAutoTrade(); }, 20000);
}
