'use strict';
/* "CPR sweep strategy" card on the Nifty page (backend/cpr_sweep.py): today's levels, the paper-test log and the on/off switch. */
import { CONFIG } from './config.js';
import { DOM } from './dom-utils.js';

const $ = id => document.getElementById(id);
const num = (v, d = 2) => (v != null && Number.isFinite(+v) ? (+v).toLocaleString('en-IN', { minimumFractionDigits: d, maximumFractionDigits: d }) : '--');
const url = p => `${CONFIG.PROXY_BASE || ''}/api/cpr${p}`;
let wired = false;

function render(d) {
  $('cpr-paper').checked = d.settings.paper_trade;
  const L = d.levels;
  DOM.setHtml('cpr-levels', L
    ? `CPR <b>${num(L.bottom)} – ${num(L.top)}</b> · pivot ${num(L.pivot)} · R1 ${num(L.r1)} · S1 ${num(L.s1)} · previous high ${num(L.pdh)} / low ${num(L.pdl)}` +
      (d.vwap ? ` · VWAP ${num(d.vwap)}` : '') + (d.price ? ` · Nifty ${num(d.price)}` : '') +
      (d.asof ? ` <span class="muted small">(session of ${DOM.esc(d.asof.slice(0, 10))})</span>` : '')
    : '<span class="muted">Levels need the broker data connection.</span>');
  const s = d.stats, R = d.rules;
  const byOption = d.exit_levels === 'option_day', opt = d.trades.filter(t => t.opt_exit).length;
  $('cpr-trial').hidden = byOption;
  if (R) DOM.setText('cpr-rules', byOption
    ? `Stop at the option’s own low of the day, target at its high of the day (Paper page → auto-trade settings), skipped when the next level is under ${R.room_min} points away; else exit at 15:15.`
    : `Stop ${R.buffer} points beyond the sweep (${R.min_risk} to ${R.max_risk} points, wider setups skipped), target ${R.target} points, ` +
    `skipped when the next level is under ${R.room_min} points away; else exit at 15:15.`);
  DOM.setText('cpr-stats', `${s.closed} of ${s.target} paper trades done since ${R ? R.since : 'the rule change'} · ${s.wins} won · P&L ₹${num(s.pnl, 0)} ` +
    `(after ₹20 a leg only; real costs are higher)` + (opt ? ` · ${opt} of the listed trades used the option’s day low / high` : '') + (s.old ? ` · earlier rules: ${s.old} trades, ₹${num(s.old_pnl, 0)}` : ''));
  DOM.setHtml('cpr-body', d.trades.map(t => `<tr>
      <td>${DOM.esc(t.day)}</td><td>${new Date(t.signal_time).toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata', hour: '2-digit', minute: '2-digit', hour12: false })}</td>
      <td><span class="badge ${t.dir > 0 ? 'badge-buy' : 'badge-sell'}">${t.dir > 0 ? 'CE' : 'PE'}</span>${t.old_rules ? '<div class="sc-s" title="Recorded under the first rules: stop 5 beyond the sweep (15 to 150), no target">old rules</div>' : ''}</td>
      <td>${num(t.spot)}</td><td>${t.opt_exit ? '--' : num(t.stop)}</td><td>${t.opt_exit || t.target == null ? '--' : num(t.target)}</td>
      <td>${DOM.esc(t.contract || '--')}</td><td title="${DOM.esc(t.note || '')}">${DOM.esc(t.status)}${t.note ? `<div class="sc-s">${DOM.esc(t.note)}</div>` : ''}</td>
      <td class="${t.pnl > 0 ? 'up' : t.pnl < 0 ? 'down' : ''}">${t.pnl == null ? '--' : '₹' + num(t.pnl, 0)}</td>
      <td>${t.room_pts == null ? (t.room_ok ? 'open' : '--') : num(t.room_pts, 0) + ' pts'}</td></tr>`).join('')
    || '<tr><td colspan="10" class="empty-cell">No signals yet.</td></tr>');
}

export async function loadCpr() {
  if (!$('cpr-card')) return;
  if (!wired) {
    wired = true;
    $('cpr-paper').addEventListener('change', async e => {
      const res = await fetch(url('/settings'), { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ paper_trade: e.target.checked }) });
      if (!res.ok) e.target.checked = !e.target.checked;
    });
  }
  try {
    const res = await fetch(url(''), { cache: 'no-store' });
    if (!res.ok) throw new Error(res.status);
    render(await res.json());
  } catch (e) { DOM.setText('cpr-levels', 'Could not load: ' + e.message); }
}
