'use strict';
/* "Risk rules" inside the Capital part of the Paper Trade page (backend/risk.py). */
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

async function loadRules() {
  const d = await call('/risk');
  for (const [k, id] of Object.entries(FIELDS)) if (document.activeElement !== $(id)) $(id).value = d.rules[k];
  $('risk-events').checked = d.rules.skip_events;
  $('risk-today').textContent = `Capital used: ₹${num(d.capital_used, 0)}. Today: ${d.today.taken} trades, closed P&L ₹${num(d.today.pnl, 0)}, ${d.today.streak} losses in a row.`;
}

export async function loadRisk() {
  if (!$('risk-card')) return;
  if (!wired) {
    wired = true;
    $('risk-trades').addEventListener('change', async () => {          // sits under Automatic paper trading: saved on its own, the other rules as stored
      const value = Math.max(0, Math.min(100, Math.round(Number($('risk-trades').value) || 0)));
      try { await post('/risk', { ...(await call('/risk')).rules, max_trades: value }); say('at-msg', value ? `Saved. At most ${value} trades a day.` : 'Saved. No limit on trades a day.'); await loadRules(); }
      catch (e) { say('at-msg', 'Not saved: ' + e.message, true); }
    });
    $('risk-save').addEventListener('click', async () => {
      const body = { skip_events: $('risk-events').checked };
      for (const [k, id] of Object.entries(FIELDS)) body[k] = Number($(id).value) || 0;
      try { await post('/risk', body); say('risk-msg', 'Saved.'); await loadRules(); } catch (e) { say('risk-msg', e.message, true); }
    });
  }
  try { await loadRules(); } catch (e) { say('risk-msg', 'Could not load: ' + e.message, true); }
}
