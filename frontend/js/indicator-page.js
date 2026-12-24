'use strict';
/* The Indicator page: the built-in strategies (tab "Default") and the settings saved from the Backtest or Chart page (tab "Customized"), with edit and delete
   in both. A built-in cannot be erased from the app: "Delete" takes it off your lists, and it can be restored here. */
import { CONFIG } from './config.js';
import { DOM } from './dom-utils.js';
import { sltpText, DISTANCE_KEYS } from './backtest-utils.js';
import { fieldsFor, fieldValue, collect } from './strategy-form.js';
import { builtins, builtinSettings, defaults, refreshStrategies } from './chart-strategy.js';

const $ = id => document.getElementById(id);
let tab = 'default', presets = [], hidden = [], running = [], open = [], editing = null, wired = false;

/** The two lists. A built-in saved under its own name shows its saved settings in both ("edited"). "!id" in `removed` = cleared from the Removed section too. Pure. */
export function lists(builtinList, saved, removed) {
  const byName = new Map(saved.map(p => [p.name, p]));
  const all = builtinList.map(([id, name]) => ({ id, name, edited: byName.get(name) || null }));
  const names = new Set(builtinList.map(([, name]) => name));
  return {
    shown: all.filter(b => !removed.includes(b.id)), removed: all.filter(b => removed.includes(b.id) && !removed.includes('!' + b.id)),
    cleared: all.filter(b => removed.includes('!' + b.id)).length,
    custom: saved.map(p => ({ ...p, builtin: names.has(p.name) })),
  };
}

async function call(path, method = 'GET', body) {
  const r = await fetch(`${CONFIG.PROXY_BASE || ''}${path}`, { method, cache: 'no-store', headers: body ? { 'Content-Type': 'application/json' } : {}, body: body ? JSON.stringify(body) : undefined });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof j.detail === 'string' ? j.detail : `Could not do that (HTTP ${r.status}).`);
  return j;
}

function say(text, bad = false) { const e = $('ind-msg'); e.textContent = text; e.style.color = bad ? 'var(--down)' : ''; }

function describe(settings) {
  try { return `${settings.tf || 5} min candles · ${sltpText(settings)}`; }
  catch { return settings.strategy || ''; }
}

function row(name, settings, badges, buttons) {
  return `<div class="ind-row"><div class="ind-info"><b>${DOM.esc(name)}</b>${badges.map(b => ` <span class="ind-badge">${DOM.esc(b)}</span>`).join('')}`
    + `<div class="muted small">${DOM.esc(describe(settings))}</div></div><div class="ind-actions">`
    + buttons.map(([act, text, key]) => `<button type="button" class="btn btn-ghost btn-sm" data-act="${act}" data-key="${DOM.esc(key)}">${text}</button>`).join('')
    + '</div></div>';
}

function draw() {
  const l = lists(builtins(), presets, hidden);
  const state = name => running.filter(s => s.name === name).flatMap(s => s.approved ? ['Running', 'Approved'] : ['Running']);
  for (const b of $('ind-tabs').querySelectorAll('button')) b.setAttribute('aria-selected', String(b.dataset.tab === tab));
  let html;
  if (tab === 'default') {
    html = l.shown.map(b => row(b.name, b.edited?.settings || builtinSettings(b.id), [...(b.edited ? ['Edited'] : []), ...state(b.name)],
      [['edit', 'Edit', b.id], ...(b.edited ? [['reset', 'Reset', b.id]] : []), ['hide', 'Delete', b.id]])).join('');
    if (l.removed.length) html += `<div class="ind-subhead"><h3 class="ind-sub">Removed (${l.removed.length})</h3><button type="button" class="btn btn-ghost btn-sm" data-act="clear" data-key="">Clear all</button></div>` + l.removed.map(b => row(b.name, builtinSettings(b.id), [], [['restore', 'Restore', b.id]])).join('');
    if (l.cleared) html += `<p class="muted small">${l.cleared} removed ${l.cleared === 1 ? 'strategy is' : 'strategies are'} cleared from this page. <button type="button" class="btn btn-ghost btn-sm" data-act="restore-all" data-key="">Restore all defaults</button></p>`;
  } else {
    html = l.custom.map(p => row(p.name, p.settings, [...(p.builtin ? ['Edited default'] : []), ...state(p.name)], [['edit-saved', 'Edit', p.name], ['delete', 'Delete', p.name]])).join('')
      || '<p class="muted">Nothing saved yet. Set up a strategy on the Backtest page and press Save.</p>';
  }
  $('ind-list').innerHTML = html;
}

async function load() {
  try {
    const d = await call('/api/cpr/presets');
    presets = d.presets || [];
    hidden = d.hidden || [];
  } catch (e) { say(e.message, true); }
  try {
    const d = await call('/api/strategy');
    running = d.strategies || [];
    open = (d.trades || []).filter(t => t.status === 'OPEN').map(t => t.preset);
  } catch { running = []; open = []; }
  draw();
}

/* ───────────── edit ───────────── */
async function edit(name, settings) {
  const d = await defaults();
  const pct = settings.unit === 'pct';
  editing = { name, settings };
  DOM.setText('ind-set-title', `Edit: ${name}`);
  DOM.setText('ind-set-msg', '');
  $('ind-set-name').value = '';
  $('ind-set-grid').innerHTML = fieldsFor(settings.strategy).map(f => {
    const distance = DISTANCE_KEYS.includes(f.key), label = pct && distance ? f.label.replace('points', '%') + (f.label.includes('points') ? '' : ' (%)') : f.label;
    const v = pct && distance ? settings[f.key] : fieldValue(f, settings, d), id = `ind-set-${f.key}`;       // the server's defaults are in points
    if (f.type === 'checkbox') return `<label class="ch-set-check"><input type="checkbox" id="${id}"${v ? ' checked' : ''}> ${DOM.esc(label)}</label>`;
    const control = f.type === 'select'
      ? `<select id="${id}">${f.options.map(([val, text]) => `<option value="${val}"${String(val) === String(v) ? ' selected' : ''}>${DOM.esc(text)}</option>`).join('')}</select>`
      : `<input type="number" id="${id}" min="${pct && distance ? 0 : f.min}" max="${f.max}" step="any" value="${v ?? ''}">`;
    return `<div class="fg"><label for="${id}">${DOM.esc(label)}</label>${control}</div>`;
  }).join('');
  $('ind-dlg').showModal();
}

async function keep(name) {
  const settings = collect(editing.settings.strategy, editing.settings, key => {
    const el = $(`ind-set-${key}`);
    return !el ? undefined : el.type === 'checkbox' ? el.checked : el.value;
  });
  DOM.setText('ind-set-msg', 'Saving…');
  try {
    const d = await call('/api/cpr/presets', 'PUT', { name, settings });
    $('ind-dlg').close();
    say(d.live_updated === false ? `Saved "${name}", but these settings cannot run live: paper trading keeps the earlier ones.` : `Saved "${name}".`, d.live_updated === false);
    await changed();
  } catch (e) { DOM.setText('ind-set-msg', e.message); }
}

function saveAs() {
  const name = $('ind-set-name').value.trim();
  if (!name) { DOM.setText('ind-set-msg', 'Type a name for the new copy.'); return; }
  if (presets.some(p => p.name === name) && !confirm(`"${name}" is already saved. Replace it?`)) return;
  keep(name);
}

/* ───────────── delete, restore ───────────── */
/** Delete everywhere: a running copy is stopped, the saved copy is removed, and a built-in also leaves every strategy list (it can be restored). */
async function remove(name) {
  const id = builtins().find(([, n]) => n === name)?.[0];
  const saved = presets.some(p => p.name === name), live = running.some(s => s.name === name);
  if (open.includes(name)) { say(`"${name}" has an open paper position. Close it first, or wait for it to exit.`, true); return; }
  const last = live && running.length === 1 ? ' It is the only one running: no strategy trades until you apply another.' : '';
  if (!confirm(`Delete "${name}"?${live ? ' It is running now: it will be stopped on every symbol.' : ''}${last}`
    + `${id ? ' It is a built-in strategy: it leaves the Chart and Backtest lists, and you can restore it under Default strategy.' : ''}`)) return;
  try {
    if (live) await call('/api/strategy/enable', 'POST', { enabled: false, preset: name });
    if (saved) await call('/api/cpr/presets/' + encodeURIComponent(name), 'DELETE');
    if (id && !hidden.includes(id)) hidden = (await call('/api/cpr/hidden', 'PUT', { hidden: [...hidden, id] })).hidden;
    say(`Deleted "${name}".`);
  } catch (e) { say(e.message, true); }
  await changed();
}

/** After a change: this page, then the Chart and Option chain lists and drawings. */
async function changed() {
  await load();
  await refreshStrategies();
}

async function reset(id) {
  const name = builtins().find(([v]) => v === id)[1];
  if (!confirm(`Put "${name}" back to its default settings? Your edited copy is removed.`)) return;
  try {
    if (running.some(s => s.name === name)) await call('/api/cpr/presets', 'PUT', { name, settings: builtinSettings(id) });   // a running copy takes the defaults
    else await call('/api/cpr/presets/' + encodeURIComponent(name), 'DELETE');
    say(`"${name}" is back to its default settings.`);
  } catch (e) { say(e.message, true); }
  await changed();
}

async function setHidden(next, done) {
  try { hidden = (await call('/api/cpr/hidden', 'PUT', { hidden: next })).hidden; say(done); }
  catch (e) { say(e.message, true); }
  draw();
  await refreshStrategies();
}

function act(button) {
  const { act: what, key } = button.dataset;
  const name = builtins().find(([v]) => v === key)?.[1];
  const saved = n => presets.find(p => p.name === n);
  say('');
  if (what === 'edit') edit(name, saved(name)?.settings || builtinSettings(key));
  if (what === 'edit-saved') edit(key, saved(key).settings);
  if (what === 'delete') remove(key);
  if (what === 'reset') reset(key);
  if (what === 'restore') setHidden(hidden.filter(x => x !== key), `"${name}" is back in the list.`);
  if (what === 'hide') remove(name);
  if (what === 'clear') {
    const gone = lists(builtins(), presets, hidden).removed.map(b => b.id);
    if (confirm(`Clear all ${gone.length} from the Removed list? They stay off the Chart and Backtest lists.`))
      setHidden([...hidden, ...gone.map(id => '!' + id)], 'Cleared the Removed list.');
  }
  if (what === 'restore-all') setHidden([], 'All default strategies are back in the list.');
}

export function openIndicatorPage() {
  if (!wired) {
    wired = true;
    $('ind-tabs').addEventListener('click', e => { const b = e.target.closest('button'); if (b) { tab = b.dataset.tab; say(''); draw(); } });
    $('ind-list').addEventListener('click', e => { const b = e.target.closest('button[data-act]'); if (b) act(b); });
    $('ind-set-form').addEventListener('submit', e => { e.preventDefault(); keep(editing.name); });
    $('ind-set-saveas').addEventListener('click', saveAs);
    $('ind-set-close').addEventListener('click', () => $('ind-dlg').close());
  }
  say('');
  load();
}
