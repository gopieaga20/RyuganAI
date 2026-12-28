'use strict';
/* Chart page: one symbol's candles with the picked strategy's signals, that strategy's settings, and the switches that apply it to paper trading
   and alerts (POST /api/strategy/apply). */
import { CONFIG } from './config.js';
import { DOM } from './dom-utils.js';
import { ChartView, CHART_OVERLAYS } from './chart-view.js';
import { mountStrategyPicker, onStrategyChange, chosenStrategy, savePreset, defaults } from './chart-strategy.js';
import { CHART_TF, DEFAULT_TF } from './timeframes.js';
import { sessionChange } from './scan-utils.js';
import { collect, formHtml, toUnit, unitOf } from './strategy-form.js';
import { symbolMatches } from './symbol-search.js';
import { WL } from './watchlist.js';

const $ = id => document.getElementById(id);
const base = () => `${CONFIG.PROXY_BASE || ''}/api`;
const fmt = v => (v == null || !Number.isFinite(v) ? '--' : v.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 }));
const store = {
  get(k) { try { return localStorage.getItem(k); } catch { return null; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch { /* not remembered */ } },
};
const INDICES = [['NIFTY 50', 'Nifty 50 index'], ['BANKNIFTY', 'Nifty Bank index'], ['SENSEX', 'BSE Sensex index']];

let sel = { sym: 'NIFTY 50', tf: DEFAULT_TF, candles: [] };
let started = false, ready = false;
let stocks = null;                 // [[symbol, name]] of every NSE stock, read once
let applied = { applied: [], alert: false };

/* ───────────── symbol ───────────── */
export async function selectSymbol(sym, tf) {
  sel.sym = String(sym || 'NIFTY 50').replace(/\.NS$/i, '').trim().toUpperCase();
  if (tf) sel.tf = tf;
  sel.candles = [];
  if (!ready) return;                                      // the page is opened right after: it loads the symbol then
  remember();
  ChartView.reset(sel.sym);
  DOM.setText('ch-price', '--'); DOM.setText('ch-chg', ''); DOM.setText('ch-sub', 'Loading…');
  DOM.setText('ch-title', sel.sym);
  drawWatch();
  document.querySelectorAll('#ch-tf button').forEach(b => b.classList.toggle('active', b.dataset.tf === sel.tf));
  loadApplied();
  const n = await ChartView.load(sel.sym, sel.tf);
  if (n === 0) DOM.setText('ch-sub', 'No candles for this symbol / timeframe');
}

function remember() {
  if ($('tab-chart').classList.contains('active')) {
    try { history.replaceState(null, '', `#/chart?s=${encodeURIComponent(sel.sym)}`); } catch { /* the address stays as it is */ }
  }
}

async function loadStocks() {
  if (stocks) return stocks;
  try {
    const r = await fetch(`${base()}/stocks`);
    if (!r.ok) throw new Error(r.status);
    stocks = (await r.json()).stocks.map(s => [s.symbol, s.name || '']);
  } catch { return []; }                                   // asked again at the next keystroke
  return stocks;
}

function drawMatches() {
  const found = symbolMatches([...INDICES, ...(stocks || [])], $('ch-pop-search').value);
  DOM.setHtml('ch-pop-list', found.map(([s, n]) => `<button type="button" role="option" class="ch-opt${s === sel.sym ? ' active' : ''}" data-sym="${DOM.esc(s)}"><b>${DOM.esc(s)}</b><span>${DOM.esc(n)}</span></button>`).join('')
    || '<div class="ch-opt-none">No stock matches.</div>');
}

function openPicker(open) {
  $('ch-pop').hidden = !open;
  $('ch-pick-btn').setAttribute('aria-expanded', String(open));
  if (!open) return;
  $('ch-pop-search').value = '';
  drawMatches();
  loadStocks().then(drawMatches);
  $('ch-pop-search').focus();
}

/* ───────────── watchlist ───────────── */
/** "Add to watchlist", or a tick when the symbol is in one of the user's own lists. */
function drawWatch() {
  const b = $('ch-wl');
  if (!b) return;
  const has = WL.has(sel.sym);
  b.hidden = !sel.sym;
  b.disabled = has;
  b.textContent = has ? '✓ In watchlist' : '＋ Add to watchlist';
}

/* ───────────── apply ───────────── */
function drawApply() {
  const strategy = chosenStrategy();
  const off = !!applied.stock_off;                     // a stock has no strategy controls
  for (const el of [$('ch-paper').closest('label'), $('ch-strategy').closest('label'), $('ch-strategy-default').closest('label'), $('ch-settings-btn')]) el.style.display = off ? 'none' : '';
  const on = strategy ? applied.applied.includes(strategy.name) : applied.applied.length > 0;     // with none picked it shows whether anything is applied
  $('ch-paper').checked = on;
  $('ch-paper').disabled = applied.options === false;                                            // only a symbol without options cannot be paper traded
  $('ch-alert').checked = !!applied.alert;
  $('ch-paper').title = applied.options === false ? 'No options on this symbol' : strategy ? `Paper trade ${sel.sym} with “${strategy.name}”` : 'Pick a saved or default strategy first to turn it on';
  DOM.setText('ch-paper-label', 'Paper trade');
  DOM.setHtml('ch-applied', off ? '<span class="muted small">Strategies run on Nifty 50, Bank Nifty and Sensex only.</span>' : applied.applied.length
    ? `<span class="muted small">Applied on ${DOM.esc(sel.sym)}:</span> ` + applied.applied.map(n => `<span class="ch-chip">${DOM.esc(n)}<button type="button" data-remove="${DOM.esc(n)}" aria-label="Stop paper trading ${DOM.esc(n)}">✕</button></span>`).join('')
    : `<span class="muted small">${applied.options === false ? 'No options on this symbol: alerts only.' : strategy ? 'Paper trading is off on this symbol.' : 'Pick a strategy above to turn paper trading on.'}</span>`);
}

async function loadApplied() {
  const sym = sel.sym;
  DOM.setText('ch-apply-msg', '');
  applied = { applied: [], alert: false };
  drawApply();
  try {
    const r = await fetch(`${base()}/strategy/symbol?symbol=${encodeURIComponent(sym)}`, { cache: 'no-store' });
    if (!r.ok || sym !== sel.sym) return;
    applied = await r.json();
    drawApply();
  } catch { /* the switches stay off */ }
}

async function change(body, done) {
  const sym = sel.sym;
  DOM.setText('ch-apply-msg', 'Saving…');
  try {
    const r = await fetch(`${base()}/strategy/apply`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ symbol: sym, ...body }) });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(typeof j.detail === 'string' ? j.detail : 'Could not change it');
    if (sym !== sel.sym) return;
    applied = j;
    DOM.setText('ch-apply-msg', done);
  } catch (e) { DOM.setText('ch-apply-msg', e.message); }
  drawApply();
}

/* ───────────── settings ───────────── */
async function drawSettings() {
  const strategy = chosenStrategy();
  $('ch-settings-btn').disabled = !strategy;
  $('ch-settings-btn').title = strategy ? `Settings of ${strategy.name}` : 'Pick one strategy to change its settings';
  if (!strategy) { $('ch-settings').close(); return; }
  if (!$('ch-settings').open) return;
  const d = await defaults();
  const s = strategy.settings;
  DOM.setText('ch-set-title', `Settings: ${strategy.name}`);
  showForm(s, d);
}

/** Draw the form for these settings, in their own unit. */
function showForm(settings, d) {
  DOM.setHtml('ch-set-grid', formHtml(settings, d, 'set', v => DOM.esc(v)));
  $('ch-set-grid').dataset.unit = unitOf(settings);
}

const formValue = key => { const el = $(`set-${key}`); return !el ? undefined : el.type === 'checkbox' ? el.checked : el.value; };

/** "Distances in" was changed: the same distances, shown in the other unit (nothing is saved yet). */
async function changeUnit() {
  const strategy = chosenStrategy(), d = await defaults();
  if (!strategy) return;
  const typed = collect(strategy.settings.strategy, toUnit(strategy.settings, $('ch-set-grid').dataset.unit, d), formValue);
  showForm(toUnit({ ...typed, unit: $('ch-set-grid').dataset.unit }, $('set-unit').value, d), d);
}

async function saveSettings(e) {
  e.preventDefault();
  const strategy = chosenStrategy();
  if (!strategy) return;
  const settings = collect(strategy.settings.strategy, toUnit(strategy.settings, $('set-unit').value, await defaults()), formValue);
  DOM.setText('ch-set-msg', 'Saving…');
  try {
    const live = await savePreset(strategy.name, settings);
    DOM.setText('ch-set-msg', live ? 'Saved.' : 'Saved, but these settings cannot run live: paper trading keeps the earlier ones.');
  } catch (err) { DOM.setText('ch-set-msg', err.message); }
}

/* ───────────── page ───────────── */
function showChange(candles) {
  const el = $('ch-chg'), pct = sessionChange(candles);
  el.textContent = pct == null ? '' : `${pct >= 0 ? '+' : ''}${pct.toFixed(2)}%`;
  el.className = 'ch-chg ' + (pct >= 0 ? 'up' : 'down');
}

function wire() {
  $('ch-tf').innerHTML = CHART_TF.map(t => `<button type="button" data-tf="${t.key}">${t.label}</button>`).join('');
  $('ch-tf').addEventListener('click', e => { const b = e.target.closest('button'); if (b) { store.set('ryugan_chart_tf', b.dataset.tf); selectSymbol(sel.sym, b.dataset.tf); } });
  const savedTf = store.get('ryugan_chart_tf');
  if (CHART_TF.some(t => t.key === savedTf)) sel.tf = savedTf;

  $('ch-pick-btn').addEventListener('click', () => openPicker($('ch-pop').hidden));
  $('ch-pop-search').addEventListener('input', drawMatches);
  $('ch-pop-search').addEventListener('keydown', e => {
    if (e.key !== 'Enter') return;
    e.preventDefault();
    const first = $('ch-pop-list').querySelector('[data-sym]');
    if (first) { openPicker(false); selectSymbol(first.dataset.sym); }
  });
  $('ch-pop-list').addEventListener('click', e => { const b = e.target.closest('[data-sym]'); if (b) { openPicker(false); selectSymbol(b.dataset.sym); } });
  document.addEventListener('click', e => { if (!$('ch-pop').hidden && !e.target.closest('.ch-pick')) openPicker(false); });

  mountStrategyPicker($('ch-strategy'), $('ch-strategy-default'));
  onStrategyChange(() => { ChartView.reloadStrategy(); drawApply(); drawSettings(); DOM.setText('ch-set-msg', ''); });
  WL.onChange(drawWatch);
  $('ch-wl').addEventListener('click', () => {
    const list = WL.add(sel.sym);
    DOM.setText('ch-apply-msg', `Added ${sel.sym} to the watchlist “${list}” and the Option chain page.`);
  });
  $('ch-paper').addEventListener('change', e => {
    const strategy = chosenStrategy();
    if (!strategy) {                                    // none picked: off removes every applied strategy; on needs one picked first
      if (e.target.checked) { e.target.checked = false; DOM.setText('ch-apply-msg', 'Pick a strategy in the Strategy list first, then turn this on.'); return; }
      (async () => { for (const n of [...applied.applied]) await change({ name: n, apply: false }, 'Paper trading is off on this symbol.'); })();
      return;
    }
    change({ name: strategy.name, settings: strategy.settings, apply: e.target.checked },
      e.target.checked ? 'Applied: its signals are paper traded from now on.' : 'Removed from paper trading.');
  });
  $('ch-alert').addEventListener('change', e => change({ alert: e.target.checked }, e.target.checked ? 'Alerts on.' : 'Alerts off.'));
  $('ch-applied').addEventListener('click', e => { const b = e.target.closest('[data-remove]'); if (b) change({ name: b.dataset.remove, apply: false }, 'Removed from paper trading.'); });

  $('ch-settings-btn').addEventListener('click', () => {
    DOM.setText('ch-set-msg', '');
    $('ch-settings').showModal();
    drawSettings();
  });
  $('ch-set-close').addEventListener('click', () => $('ch-settings').close());
  $('ch-settings').addEventListener('click', e => { if (e.target === $('ch-settings')) $('ch-settings').close(); });     // a click outside the box
  $('ch-set-form').addEventListener('submit', saveSettings);
  $('ch-set-grid').addEventListener('change', e => { if (e.target.id === 'set-unit') changeUnit(); });
  $('ch-set-reset').addEventListener('click', async () => {
    const strategy = chosenStrategy(), d = await defaults();
    showForm(strategy.start, d);
    DOM.setText('ch-set-msg', 'Defaults filled in: press Save settings to keep them.');
  });
}

function wireChart() {
  const saved = (() => { try { return JSON.parse(store.get('ryugan_overlays_v2') || '{}'); } catch { return {}; } })();
  $('ch-ovl').innerHTML = CHART_OVERLAYS.map(o => `<label class="chip-toggle"><input type="checkbox" data-ov="${o.id}"${saved[o.id] ?? o.on ? ' checked' : ''}><span>${o.label}</span></label>`).join('');
  const ok = ChartView.init($('ch-main'), (candles, tf) => {
    sel.candles = candles;
    const last = candles[candles.length - 1];
    DOM.setText('ch-sub', last ? `${candles.length} candles · ${tf.label}` : '');
    if (last) DOM.setText('ch-price', fmt(last.c));
    showChange(candles);
  });
  const fmtTime = c => c ? new Date(c.ts).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', hour12: false, day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' }) : '';
  ChartView.onReplay(r => {
    $('rp-bar').style.display = r.on ? '' : 'none';
    $('rp-toggle').classList.toggle('active', r.on);
    $('rp-toggle').textContent = r.on ? '⏹ Stop replay' : '⏵ Replay';
    if (r.on) {
      $('rp-slider').min = 60; $('rp-slider').max = Math.max(60, r.total - 1); $('rp-slider').value = r.idx;
      $('rp-play').textContent = r.playing ? '⏸' : '▶';
      $('rp-label').textContent = `bar ${r.idx + 1}/${r.total} · ${fmtTime(r.candle)} IST`;
      if (r.candle) DOM.setText('ch-price', fmt(r.candle.c));
    } else {
      const last = sel.candles[sel.candles.length - 1];
      if (last) DOM.setText('ch-price', fmt(last.c));
    }
  });
  $('rp-toggle').addEventListener('click', () => {
    if (ChartView.replaying) ChartView.stopReplay();
    else if (!ChartView.startReplay()) DOM.setText('ch-sub', 'Not enough candles to replay (need 60+). Pick a longer timeframe.');
  });
  $('rp-exit').addEventListener('click', () => ChartView.stopReplay());
  $('rp-play').addEventListener('click', () => ChartView.playReplay($('rp-play').textContent !== '⏸'));
  $('rp-fwd').addEventListener('click', () => { ChartView.playReplay(false); ChartView.stepReplay(1); });
  $('rp-back').addEventListener('click', () => { ChartView.playReplay(false); ChartView.stepReplay(-1); });
  $('rp-speed').addEventListener('change', e => ChartView.setReplaySpeed(+e.target.value));
  $('rp-slider').addEventListener('input', e => { const i = +e.target.value; ChartView.playReplay(false); ChartView.setReplayIdx(i); });   // read first: pausing re-syncs the slider
  document.addEventListener('keydown', e => {
    if ($('ch-settings').open || !ChartView.replaying || /INPUT|SELECT|TEXTAREA/.test(document.activeElement?.tagName || '') && document.activeElement.type !== 'range') return;
    if (e.key === 'ArrowRight') { ChartView.playReplay(false); ChartView.stepReplay(1); }
    else if (e.key === 'ArrowLeft') { ChartView.playReplay(false); ChartView.stepReplay(-1); }
    else if (e.key === ' ') { e.preventDefault(); $('rp-play').click(); }
  });
  if (ok) for (const o of CHART_OVERLAYS) if (saved[o.id] !== undefined) ChartView.setOverlay(o.id, saved[o.id]);
  $('ch-ovl').addEventListener('change', e => {
    const id = e.target.dataset.ov; if (!id) return;
    saved[id] = e.target.checked; store.set('ryugan_overlays_v2', JSON.stringify(saved));
    ChartView.setOverlay(id, e.target.checked);
  });
  $('ch-fit').addEventListener('click', () => ChartView.fit());
  const panel = $('dash-chart'), fullBtn = $('ch-full');
  const setFull = on => {
    if (on) window.scrollTo(0, 0);                                            // a scrolled page would leave a gap above the panel
    panel.classList.toggle('full', on); document.body.classList.toggle('chart-full-open', on);
    fullBtn.textContent = on ? '✕ Exit full view' : '⛶ Full view';
    for (const ms of [0, 80, 300]) setTimeout(() => ChartView.resize(), ms);   // refit once the new layout has settled
  };
  fullBtn.addEventListener('click', () => setFull(!panel.classList.contains('full')));
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && panel.classList.contains('full') && !$('ch-settings').open) setFull(false); });
}

/** The symbol search in the top bar opens its chart. */
export function initChartPage() {
  if (started) return;
  started = true;
  const search = $('top-search');
  const go = () => { if (!search.value.trim()) return; const v = search.value; search.value = ''; window.switchTab('chart'); selectSymbol(v); };
  search?.addEventListener('keydown', e => { if (e.key === 'Enter') { go(); search.blur(); } });
  search?.addEventListener('change', go);
}

/** The chart is built the first time the page is shown (it needs the page's size). */
export function openChartPage() {
  const fromAddress = new URLSearchParams(location.hash.split('?')[1] || '').get('s');
  if (!ready) {
    ready = true;
    wire();
    wireChart();
    drawSettings();
    selectSymbol(fromAddress || sel.sym);
    return;
  }
  remember();
  ChartView.resize();
  loadApplied();                                   // a strategy may have been deleted or stopped on another page
  drawWatch();
}

export function onThemeChange() { ChartView.applyTheme(); }
