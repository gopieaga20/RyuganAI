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
  const s = d.stats;
  DOM.setText('cpr-stats', `${s.closed} of ${s.target} paper trades done · ${s.wins} won · P&L ₹${num(s.pnl, 0)} (after ₹20 a leg only; real costs are higher)`);
  DOM.setHtml('cpr-body', d.trades.map(t => `<tr>
      <td>${DOM.esc(t.day)}</td><td>${new Date(t.signal_time).toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata', hour: '2-digit', minute: '2-digit', hour12: false })}</td>
      <td><span class="badge ${t.dir > 0 ? 'badge-buy' : 'badge-sell'}">${t.dir > 0 ? 'CE' : 'PE'}</span></td><td>${num(t.spot)}</td><td>${num(t.stop)}</td>
      <td>${DOM.esc(t.contract || '--')}</td><td title="${DOM.esc(t.note || '')}">${DOM.esc(t.status)}${t.note ? `<div class="sc-s">${DOM.esc(t.note)}</div>` : ''}</td>
      <td class="${t.pnl > 0 ? 'up' : t.pnl < 0 ? 'down' : ''}">${t.pnl == null ? '--' : '₹' + num(t.pnl, 0)}</td>
      <td>${t.room_ok == null ? '--' : t.room_ok ? `${t.room_pts == null ? 'open' : num(t.room_pts, 0) + ' pts'}` : `<span class="down" title="The shadow room check would have skipped this trade">${num(t.room_pts, 0)} pts · skip</span>`}</td></tr>`).join('')
    || '<tr><td colspan="9" class="empty-cell">No signals yet.</td></tr>');
  const sh = d.shadow;
  DOM.setText('cpr-shadow', sh ? `Shadow room check (not traded): next resistance / support at least ${sh.min_room} points away. ` +
    `It would have kept ${sh.kept} of ${sh.kept + sh.skipped} closed trades (${sh.kept_wins} won, ₹${num(sh.kept_pnl, 0)}); the ${sh.skipped} it would skip made ₹${num(sh.skipped_pnl, 0)}.` : '');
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
