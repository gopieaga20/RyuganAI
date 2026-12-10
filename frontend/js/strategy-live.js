'use strict';
/* "Saved strategy, live" card on the Nifty page (backend/strategy_live.py): per symbol, pick saved Backtest settings and switch paper trading and alerts on or off. */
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
  renderSymbols(d.symbols || []);
  if (!msg.dataset.keep) msg.textContent = '';
  DOM.setHtml('strat-body', d.trades.map(t => `<tr>
      <td>${DOM.esc(t.day)}</td><td>${new Date(t.entry_t * 1000).toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata', hour: '2-digit', minute: '2-digit', hour12: false })}</td>
      <td>${DOM.esc(t.symbol || 'NIFTY')} <span class="badge ${t.dir > 0 ? 'badge-buy' : 'badge-sell'}">${t.dir > 0 ? 'CE' : 'PE'}</span><div class="sc-s">${DOM.esc(t.preset || '')}</div></td>
      <td>${num(t.spot)}</td><td>${num(t.stop)}</td><td>${t.target == null ? '--' : num(t.target)}</td>
      <td>${DOM.esc(t.contract || '--')}</td><td title="${DOM.esc(t.note || '')}">${DOM.esc(t.status)}${t.note ? `<div class="sc-s">${DOM.esc(t.note)}</div>` : ''}</td>
      <td class="${t.pnl > 0 ? 'up' : t.pnl < 0 ? 'down' : ''}">${t.pnl == null ? '--' : '₹' + num(t.pnl, 0)}</td></tr>`).join('')
    || '<tr><td colspan="9" class="empty-cell">No trades yet.</td></tr>');
}

let presets = [];

function strategyCell(r) {
  const chips = r.strategies.map(n => `<span class="pill" data-strategy="${DOM.esc(n)}" style="display:inline-flex;gap:4px;align-items:center;margin:0 6px 4px 0">${DOM.esc(n)}
      <button type="button" class="btn btn-ghost btn-sm" data-drop title="Remove from ${DOM.esc(r.symbol)}" style="padding:0 6px">✕</button></span>`).join('');
  const options = presets.filter(p => !r.strategies.includes(p.name) && !(r.index && p.settings?.strategy === 'vwap_sr_stock'))
    .map(p => { const bad = liveProblem(p.settings); return `<option value="${DOM.esc(p.name)}"${bad ? ' disabled' : ''}>${DOM.esc(p.name)}${bad ? ' (' + DOM.esc(bad) + ')' : ''}</option>`; }).join('');
  return `${chips}<select data-add aria-label="Add a strategy to ${DOM.esc(r.symbol)}" style="min-width:190px"><option value="">${presets.length ? 'Select strategy…' : 'Save one on the Backtest page'}</option>${options}</select>`;
}

function fundCell(r) {
  if (r.index) return '<span class="muted">index</span>';
  const f = r.fundamentals;
  const n = v => (v == null ? '--' : (+v).toFixed(1));
  const facts = !f ? '<span class="muted">unknown</span>'
    : `<span class="${f.stale ? 'muted' : f.pass ? 'up' : 'down'}" title="${DOM.esc(f.failed.join('; '))}">${f.stale ? 'old data' : f.pass ? 'passes' : 'fails'} · ${n(f.score)}/50</span><div class="sc-s">P/E ${n(f.pe)} · P/B ${n(f.pb)} · EV/EBITDA ${n(f.ev_ebitda)} · D/E ${f.debt_equity == null ? '--' : f.debt_equity}</div>`;
  return `${facts}${r.event ? `<div class="sc-s down">Today: ${DOM.esc(r.event)}</div>` : ''}
    <select data-f="fund_check" aria-label="Fundamental check ${DOM.esc(r.symbol)}"><option value="show">Show only</option><option value="gate"${r.fund_check === 'gate' ? ' selected' : ''}>CE only if it passes</option></select>`;
}

function renderSymbols(rows) {
  DOM.setHtml('strat-symbols', rows.map(r => `<tr data-symbol="${DOM.esc(r.symbol)}">
      <td><b>${DOM.esc(r.symbol)}</b>${r.options ? '' : '<div class="sc-s">no options: alerts only</div>'}</td>
      <td>${strategyCell(r)}</td>
      <td>${fundCell(r)}</td>
      <td><input type="checkbox" data-f="paper" aria-label="Paper trade ${DOM.esc(r.symbol)}"${r.paper ? ' checked' : ''}${r.options ? '' : ' disabled'}></td>
      <td><input type="checkbox" data-f="alert" aria-label="Alert ${DOM.esc(r.symbol)}"${r.alert ? ' checked' : ''}></td>
      <td><input type="number" data-f="lots" min="1" max="50" value="${r.lots ?? ''}" placeholder="auto" style="width:70px"></td>
      <td><input type="number" data-f="max_trades" min="1" max="20" value="${r.max_trades ?? ''}" placeholder="no limit" style="width:90px"></td></tr>`).join('')
    || '<tr><td colspan="7" class="empty-cell">No symbols.</td></tr>');
}

function symbolBody(tr) {
  const f = k => tr.querySelector(`[data-f="${k}"]`);
  const int = k => (f(k).value.trim() === '' ? null : Math.round(+f(k).value));
  return { symbol: tr.dataset.symbol, strategies: [...[...tr.querySelectorAll('[data-strategy]')].map(c => c.dataset.strategy), tr.querySelector('[data-add]').value].filter(Boolean),
    paper: f('paper').checked, alert: f('alert').checked, lots: int('lots'), max_trades: int('max_trades'), fund_check: f('fund_check')?.value || 'show' };
}

async function post(body, path) {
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
    const save = async tr => {
      try { await post(symbolBody(tr), 'symbol'); say(`Saved ${tr.dataset.symbol}.`); } catch (err) { say(err.message, true); }
      delete msg.dataset.keep; loadStrategyLive();
    };
    $('strat-fund-refresh').addEventListener('click', async () => {
      try {
        const r = await fetch(`${base()}/risk/fundamentals/refresh`, { method: 'POST' });
        const j = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(typeof j.detail === 'string' ? j.detail : 'Could not start');
        say(`Fetching fundamentals of ${j.started} stocks: reopen this page in a few minutes.`);
      } catch (err) { say(err.message, true); }
    });
    $('strat-symbols').addEventListener('change', e => { const tr = e.target.closest('tr[data-symbol]'); if (tr) save(tr); });
    $('strat-symbols').addEventListener('click', e => {
      const b = e.target.closest('[data-drop]');
      if (!b) return;
      const tr = b.closest('tr[data-symbol]');
      b.closest('[data-strategy]').remove();
      save(tr);
    });
  }
  try {
    const pr = await fetch(`${base()}/cpr/presets`, { cache: 'no-store' });
    presets = pr.ok ? (await pr.json()).presets : [];
    const res = await fetch(`${base()}/strategy`, { cache: 'no-store' });
    if (!res.ok) throw new Error(res.status);
    render(await res.json());
  } catch (e) {
    DOM.setText('strat-state', 'Could not load: ' + e.message + ' (trying again)');
    if (retry) setTimeout(() => loadStrategyLive(false), 5000);          // the server may still be starting
  }
}
