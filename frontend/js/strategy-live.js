'use strict';
/* "Saved strategy, live" card on the Nifty page (backend/strategy_live.py): pick a saved Backtest setting and run it as paper trades on the Nifty. */
import { CONFIG } from './config.js';
import { DOM } from './dom-utils.js';
import { liveProblem } from './backtest-utils.js';

const $ = id => document.getElementById(id);
const num = (v, d = 2) => (v != null && Number.isFinite(+v) ? (+v).toLocaleString('en-IN', { minimumFractionDigits: d, maximumFractionDigits: d }) : '--');
const base = () => `${CONFIG.PROXY_BASE || ''}/api`;
let wired = false;

function render(d) {
  const msg = $('strat-msg');
  const sw = d.auto_on ? 'The auto paper-trading switch is ON.' : 'The auto paper-trading switch is OFF: turn it on below to trade.';
  const list = d.strategies || [];
  $('strat-state').textContent = list.length
    ? `Auto-trader runs ${list.length} ${list.length > 1 ? 'strategies' : 'strategy'} (up to ${d.max_open} positions open at once). ${sw} ${d.stats.closed} closed · ${d.stats.wins} won · P&L ₹${num(d.stats.pnl, 0)} (after ₹20 a leg only)`
    : `Auto-trader runs the installed CPR sweep. ${sw}` + (d.stats.closed ? ` Saved-strategy trades so far: ${d.stats.closed} closed · ${d.stats.wins} won · P&L ₹${num(d.stats.pnl, 0)}` : '');
  DOM.setHtml('strat-list', list.map(s => `<span class="pill" title="${DOM.esc(s.summary)}" style="display:inline-flex;gap:6px;align-items:center">${DOM.esc(s.name)}${s.approved ? ' · approved' : ''}${s.auto ? '' : ' · stocks: Telegram only'}
      <button type="button" class="btn btn-ghost btn-sm" data-remove="${DOM.esc(s.name)}" title="Stop running this strategy" style="padding:0 6px">✕</button></span>`).join(''));
  renderSymbols(d.symbols || []);
  for (const o of $('strat-preset').options) o.disabled = o.disabled || list.some(s => s.name === o.value) ? true : o.disabled;
  $('strat-preset').value = '';
  if (!msg.dataset.keep) msg.textContent = '';
  DOM.setHtml('strat-body', d.trades.map(t => `<tr>
      <td>${DOM.esc(t.day)}</td><td>${new Date(t.entry_t * 1000).toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata', hour: '2-digit', minute: '2-digit', hour12: false })}</td>
      <td>${DOM.esc(t.symbol || 'NIFTY')} <span class="badge ${t.dir > 0 ? 'badge-buy' : 'badge-sell'}">${t.dir > 0 ? 'CE' : 'PE'}</span><div class="sc-s">${DOM.esc(t.preset || '')}</div></td>
      <td>${num(t.spot)}</td><td>${num(t.stop)}</td><td>${t.target == null ? '--' : num(t.target)}</td>
      <td>${DOM.esc(t.contract || '--')}</td><td title="${DOM.esc(t.note || '')}">${DOM.esc(t.status)}${t.note ? `<div class="sc-s">${DOM.esc(t.note)}</div>` : ''}</td>
      <td class="${t.pnl > 0 ? 'up' : t.pnl < 0 ? 'down' : ''}">${t.pnl == null ? '--' : '₹' + num(t.pnl, 0)}</td></tr>`).join('')
    || '<tr><td colspan="9" class="empty-cell">No trades yet.</td></tr>');
}

function renderSymbols(rows) {
  DOM.setHtml('strat-symbols', rows.map(r => `<tr data-symbol="${DOM.esc(r.symbol)}">
      <td><b>${DOM.esc(r.symbol)}</b>${r.options ? '' : '<div class="sc-s">no options: alerts only</div>'}</td>
      <td>${r.usable.map(n => `<label style="display:inline-flex;gap:4px;margin-right:10px"><input type="checkbox" data-strategy="${DOM.esc(n)}"${r.strategies.includes(n) ? ' checked' : ''}>${DOM.esc(n)}</label>`).join('') || '<span class="muted">add a strategy above</span>'}</td>
      <td><input type="checkbox" data-f="paper" aria-label="Paper trade ${DOM.esc(r.symbol)}"${r.paper ? ' checked' : ''}${r.options ? '' : ' disabled'}></td>
      <td><input type="checkbox" data-f="alert" aria-label="Alert ${DOM.esc(r.symbol)}"${r.alert ? ' checked' : ''}></td>
      <td><input type="number" data-f="lots" min="1" max="50" value="${r.lots ?? ''}" placeholder="auto" style="width:70px"></td>
      <td><input type="number" data-f="max_trades" min="1" max="20" value="${r.max_trades ?? ''}" placeholder="no limit" style="width:90px"></td></tr>`).join('')
    || '<tr><td colspan="6" class="empty-cell">No symbols.</td></tr>');
}

function symbolBody(tr) {
  const f = k => tr.querySelector(`[data-f="${k}"]`);
  const int = k => (f(k).value.trim() === '' ? null : Math.round(+f(k).value));
  return { symbol: tr.dataset.symbol, strategies: [...tr.querySelectorAll('[data-strategy]:checked')].map(c => c.dataset.strategy),
    paper: f('paper').checked, alert: f('alert').checked, lots: int('lots'), max_trades: int('max_trades') };
}

async function post(body, path = 'enable') {
  const r = await fetch(`${base()}/strategy/${path}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof j.detail === 'string' ? j.detail : 'Could not change it');
  return j;
}

export async function loadStrategyLive(retry = true) {
  if (!$('strat-card')) return;
  const msg = $('strat-msg');
  if (!wired) {
    wired = true;
    const say = (t, bad) => { msg.textContent = t; msg.dataset.keep = '1'; msg.style.color = bad ? 'var(--down)' : ''; };
    $('strat-preset').addEventListener('change', async () => {
      const name = $('strat-preset').value;
      if (!name) return;
      try { await post({ enabled: true, preset: name }); say(`Added "${name}": the auto-trader now runs it too.`); } catch (e) { say(e.message, true); }
      delete msg.dataset.keep; loadStrategyLive();
    });
    $('strat-symbols').addEventListener('change', async e => {
      const tr = e.target.closest('tr[data-symbol]');
      if (!tr) return;
      try { await post(symbolBody(tr), 'symbol'); say(`Saved ${tr.dataset.symbol}.`); } catch (err) { say(err.message, true); }
      delete msg.dataset.keep; loadStrategyLive();
    });
    $('strat-list').addEventListener('click', async e => {
      const b = e.target.closest('[data-remove]');
      if (!b) return;
      try { const d = await post({ enabled: false, preset: b.dataset.remove }); say(d.enabled ? `Stopped "${b.dataset.remove}".` : 'The auto-trader is back on the CPR sweep.'); } catch (err) { say(err.message, true); }
      delete msg.dataset.keep; loadStrategyLive();
    });
  }
  try {
    const pr = await fetch(`${base()}/cpr/presets`, { cache: 'no-store' });
    const presets = pr.ok ? (await pr.json()).presets : [];
    const sel = $('strat-preset'), keep = sel.value;
    sel.innerHTML = '<option value="">Add a saved strategy…</option>'
      + presets.map(p => { const bad = liveProblem(p.settings); return `<option value="${DOM.esc(p.name)}"${bad ? ' disabled' : ''}>${DOM.esc(p.name)}${bad ? ' (' + DOM.esc(bad) + ')' : ''}</option>`; }).join('');
    if (keep && [...sel.options].some(o => o.value === keep && !o.disabled)) sel.value = keep;
    const res = await fetch(`${base()}/strategy`, { cache: 'no-store' });
    if (!res.ok) throw new Error(res.status);
    render(await res.json());
  } catch (e) {
    DOM.setText('strat-state', 'Could not load: ' + e.message + ' (trying again)');
    if (retry) setTimeout(() => loadStrategyLive(false), 5000);          // the server may still be starting
  }
}
