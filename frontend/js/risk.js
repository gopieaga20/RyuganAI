'use strict';
/* "Risk rules" and "Research log" cards on the Paper page (backend/risk.py, backend/research.py). */
import { CONFIG } from './config.js';
import { DOM } from './dom-utils.js';

const $ = id => document.getElementById(id);
const base = () => `${CONFIG.PROXY_BASE || ''}/api`;
const num = (v, d = 2) => (v != null && Number.isFinite(+v) ? (+v).toLocaleString('en-IN', { minimumFractionDigits: d, maximumFractionDigits: d }) : '--');
const FIELDS = { capital: 'risk-capital', risk_pct: 'risk-pct', daily_loss_pct: 'risk-daily', loss_streak: 'risk-streak', max_trades: 'risk-trades', min_rr: 'risk-rr' };
let wired = false;

const say = (id, text, bad) => { const e = $(id); e.textContent = text; e.style.color = bad ? 'var(--down)' : ''; };
async function call(path, options) {
  const r = await fetch(`${base()}${path}`, { cache: 'no-store', ...options });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof j.detail === 'string' ? j.detail : `request failed (${r.status})`);
  return j;
}
const post = (path, body) => call(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) });

function range() {
  const q = new URLSearchParams();
  if ($('res-from').value) q.set('start', $('res-from').value);
  if ($('res-to').value) q.set('end', $('res-to').value);
  return q.toString() ? `?${q}` : '';
}

async function loadRules() {
  const d = await call('/risk');
  for (const [k, id] of Object.entries(FIELDS)) if (document.activeElement !== $(id)) $(id).value = d.rules[k];
  $('risk-events').checked = d.rules.skip_events;
  $('risk-today').textContent = `Capital used: ₹${num(d.capital_used, 0)}. Today: ${d.today.taken} trades, closed P&L ₹${num(d.today.pnl, 0)}, ${d.today.streak} losses in a row.`;
}

async function loadNotes() {
  const d = await call(`/research${range()}`);
  DOM.setHtml('res-body', d.notes.map(n => `<tr>
      <td>${DOM.esc(n.day)}<div class="sc-s">${DOM.esc(n.time)}</div></td>
      <td><b>${DOM.esc(n.symbol)}</b> <span class="badge ${n.side === 'BUY CE' ? 'badge-buy' : 'badge-sell'}">${n.side === 'BUY CE' ? 'CE' : 'PE'}</span><div class="sc-s">${DOM.esc(n.strategy)}</div></td>
      <td>${num(n.entry)}<div class="sc-s">stop-loss ${num(n.stop)} · target ${n.target == null ? 'none' : num(n.target)}</div>${n.option_line ? `<div class="sc-s">Option: ${DOM.esc(n.option_line)}${n.reward_risk == null ? '' : ` (${num(n.reward_risk, 1)}R)`}</div>` : ''}</td>
      <td style="max-width:360px;white-space:normal">${DOM.esc(n.rationale)}<div class="sc-s">Risks: ${DOM.esc(n.risks)}</div>${n.flags ? `<div class="sc-s down">⚠ ${DOM.esc(n.flags)}</div>` : ''}</td>
      <td>${[n.alerted ? 'alert' : '', n.traded ? 'paper' : ''].filter(Boolean).join(' + ')}</td>
      <td class="${n.pnl > 0 ? 'up' : n.pnl < 0 ? 'down' : ''}">${DOM.esc(n.result || 'pending')}${n.pnl == null ? '' : `<div class="sc-s">₹${num(n.pnl, 0)}</div>`}</td></tr>`).join('')
    || '<tr><td colspan="6" class="empty-cell">No notes yet: each strategy signal writes one.</td></tr>');
  $('res-csv').href = `${base()}/research/export${range()}`;
}

export async function loadRisk() {
  if (!$('risk-card')) return;
  if (!wired) {
    wired = true;
    $('risk-save').addEventListener('click', async () => {
      const body = { skip_events: $('risk-events').checked };
      for (const [k, id] of Object.entries(FIELDS)) body[k] = Number($(id).value) || 0;
      try { await post('/risk', body); say('risk-msg', 'Saved.'); await loadRules(); } catch (e) { say('risk-msg', e.message, true); }
    });
    $('res-from').addEventListener('change', () => loadNotes().catch(e => say('res-msg', e.message, true)));
    $('res-to').addEventListener('change', () => loadNotes().catch(e => say('res-msg', e.message, true)));
  }
  try { await loadRules(); } catch (e) { say('risk-msg', 'Could not load: ' + e.message, true); }
  try { await loadNotes(); say('res-msg', ''); } catch (e) { say('res-msg', 'Could not load: ' + e.message, true); }
}
