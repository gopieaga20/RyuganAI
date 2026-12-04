'use strict';
/* "Heavyweights trend" card on the Nifty page: the ten stocks from backend/trend.py, as of yesterday (before the open) or today so far. */
import { CONFIG } from './config.js';
import { DOM } from './dom-utils.js';

const $ = id => document.getElementById(id);
const num = (v, d = 2) => (Number.isFinite(v) ? v.toLocaleString('en-IN', { minimumFractionDigits: d, maximumFractionDigits: d }) : '--');
const pct = v => (Number.isFinite(v) ? (v >= 0 ? '+' : '') + v.toFixed(2) + '%' : '--');
const cls = v => (v > 0 ? 'up' : v < 0 ? 'down' : '');
const badge = t => `<span class="badge ${t === 'Up' ? 'badge-buy' : t === 'Down' ? 'badge-sell' : 'badge-wait'}">${t}</span>`;
let mode = null, wired = false, seq = 0;

/** Weekdays from 09:20 to the evening: today's view; otherwise the view from completed days. */
function defaultMode(now = new Date()) {
  const ist = new Date(now.toLocaleString('en-US', { timeZone: 'Asia/Kolkata' })), m = ist.getHours() * 60 + ist.getMinutes();
  return ist.getDay() % 6 !== 0 && m >= 9 * 60 + 20 && m < 18 * 60 ? 'intraday' : 'daily';
}

function render(d) {
  const o = d.overall, daily = d.mode === 'daily';
  const lean = o.lean === 'Bullish' ? 'up' : o.lean === 'Bearish' ? 'down' : '';
  DOM.setHtml('trend-summary', `<b class="${lean}" style="font-size:18px">${DOM.esc(o.lean)}</b> · ${o.counts.Up} up, ${o.counts.Down} down, ${o.counts.Sideways} sideways` +
    (d.nifty ? ` · Nifty ${num(d.nifty.price)} <span class="${cls(d.nifty.change)}">${pct(d.nifty.change)}</span>` : '') +
    (d.points != null ? ` · these stocks: about ${d.points >= 0 ? '+' : ''}${Math.round(d.points)} Nifty points` : '') +
    (d.flag ? `<div class="down" style="margin-top:6px"><b>⚠ ${DOM.esc(d.flag)}</b></div>` : ''));
  DOM.setHtml('trend-head', `<tr><th>Stock</th>${daily ? '' : '<th>Nifty points</th>'}<th>Trend</th><th>Price</th><th>${daily ? 'Last day' : 'Today'}</th><th>${daily ? 'Week' : 'Since open'}</th><th>${daily ? 'Day high / low' : 'VWAP'}</th><th>Index weight*</th></tr>`);
  DOM.setHtml('trend-body', d.rows.map(r => {
    const x = r.data, name = DOM.esc(r.symbol);
    if (!x) return `<tr><td><b>${name}</b></td><td colspan="${daily ? 5 : 6}" class="muted">no data</td><td>${r.weight}%</td></tr>`;
    const pts = daily ? '' : `<td class="${cls(r.points)}"><b>${r.points == null ? '--' : (r.points >= 0 ? '+' : '') + r.points.toFixed(1)}</b></td>`;
    const second = daily ? x.week : x.from_open;
    return `<tr data-sym="${name}" style="cursor:pointer"><td><b>${name}</b></td>${pts}<td>${badge(x.trend)}</td><td>${num(x.price)}</td><td class="${cls(x.change)}">${pct(x.change)}</td>
      <td class="${cls(second)}">${pct(second)}</td><td>${daily ? `${num(x.high)} / ${num(x.low)}` : num(x.vwap)}</td><td>${r.weight}%</td></tr>`;
  }).join(''));
  DOM.setText('trend-note', daily
    ? `Completed daily candles up to ${d.asof || '--'}: Up = close above the 20 and 50 day averages. *Approximate weights.`
    : d.asof ? `Today up to ${d.asof}: Up = above today's open and VWAP. *Approximate weights.` : 'No trading data for today yet.');
}

export async function loadTrend(next) {
  if (!$('trend-card')) return;
  mode = next || mode || defaultMode();
  for (const b of document.querySelectorAll('#trend-modes [data-mode]')) b.classList.toggle('active', b.dataset.mode === mode);
  const mine = ++seq;
  DOM.setText('trend-note', 'Loading the ten stocks (about 15 seconds)…');
  try {
    const res = await fetch(`${CONFIG.PROXY_BASE || ''}/api/trend?mode=${mode}`, { cache: 'no-store' });
    const d = await res.json();
    if (mine !== seq) return;
    if (!res.ok) throw new Error(d.detail || res.status);
    render(d);
  } catch (e) { if (mine === seq) DOM.setText('trend-note', 'Could not load the trend: ' + e.message); }
}

export function initTrend() {
  if (wired || !$('trend-card')) return;
  wired = true;
  $('trend-modes').addEventListener('click', e => { const b = e.target.closest('[data-mode]'); if (b) loadTrend(b.dataset.mode); });
  $('trend-refresh').addEventListener('click', () => loadTrend());
  $('trend-send').addEventListener('click', async () => {
    DOM.setText('trend-note', 'Sending to Telegram…');
    try {
      const res = await fetch(`${CONFIG.PROXY_BASE || ''}/api/trend/send?mode=${mode || defaultMode()}`, { method: 'POST' });
      const d = await res.json().catch(() => ({}));
      DOM.setText('trend-note', res.ok ? 'Sent to Telegram.' : d.detail || `Not sent (${res.status})`);
    } catch (e) { DOM.setText('trend-note', 'Not sent: ' + e.message); }
  });
  $('trend-body').addEventListener('click', async e => {
    const tr = e.target.closest('tr[data-sym]'); if (!tr) return;
    const { selectSymbol } = await import('./dash.js'); window.switchTab('dash'); selectSymbol(tr.dataset.sym + '.NS');
  });
}
