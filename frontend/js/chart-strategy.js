'use strict';
/* The "Strategy" picker of the Dashboard and Option chain charts: your chosen (or approved) strategies, any saved Backtest setting, or any built-in strategy
   with the settings the Backtest page starts it with. The picked one goes to GET /api/cpr/history as `cfg`; the choice is remembered in this browser. */
import { CONFIG } from './config.js';
import { inUnit, SLTP_DEFAULTS, SR_SETTINGS, SMC_SETTINGS, LIQ_SETTINGS, EMA_SETTINGS, VWMA_SETTINGS, FIB_SETTINGS, DOC_SETTINGS, DOC_NAMES, OWN_NAMES, OWN_SETTINGS, S8_SETTINGS, isSr } from './backtest-utils.js';

const KEY = 'ryugan_chart_strategy';
const OWN = { smc: SMC_SETTINGS, liq: LIQ_SETTINGS, ema: EMA_SETTINGS, vwma: VWMA_SETTINGS, fib: FIB_SETTINGS, ...Object.fromEntries(Object.keys(DOC_NAMES).map(k => [k, DOC_SETTINGS])), ...Object.fromEntries(Object.keys(OWN_NAMES).map(k => [k, k === 'r_ce' ? S8_SETTINGS : OWN_SETTINGS])) };
const listeners = [];
let presets = [];
let hidden = [];                                  // built-ins removed on the Indicator page

const FIRST = 'all';                               // no strategy is picked for you: "All applied strategies" until you choose one
/** A remembered choice, or the first one when there is none. The CPR sweep is no longer offered, so a browser that remembered it starts on "All applied". */
export const cleanChoice = v => (v === null || v === undefined || v === '' || v === 'builtin:cpr' ? FIRST : v);
const read = () => { try { return cleanChoice(localStorage.getItem(KEY)); } catch { return FIRST; } };
export const chosen = read;
export const onStrategyChange = fn => listeners.push(fn);

/** A built-in strategy as the Backtest page first sets it up: distances in % of the price. The CPR sweep is the installed one: its own defaults. */
export function builtinSettings(strategy) {
  if (strategy === 'cpr') return { strategy };
  const points = { ...SLTP_DEFAULTS, ...(isSr(strategy) ? SR_SETTINGS : OWN[strategy] || {}) };       // written in Nifty points
  return { ...inUnit(points, 'pct'), unit: 'pct', strategy, tf: isSr(strategy) ? 1 : 5 };
}

/** The picked strategy's settings with its name, or null for "my strategies" (also when a saved setting no longer exists). */
export function chosenSettings(value = read(), saved = presets, label = v => v) {
  const [kind, ...rest] = String(value).split(':');
  const id = rest.join(':');
  if (kind === 'builtin' && id) return { ...builtinSettings(id), name: label(id) };
  const p = kind === 'saved' ? saved.find(x => x.name === id) : null;
  return p ? { ...p.settings, name: p.name } : null;
}

export const builtins = () => [...document.querySelectorAll('#cbt-strategy option')].filter(o => o.value !== 'vwap_trendline' && o.value !== 'cpr').map(o => [o.value, o.textContent.replace('(installed)', '').trim()]);

/** The extra part of the history request. A saved setting's symbols and dates are not sent. minutes: the chart's candles, which S8 is worked out on. */
export function strategyQuery(minutes = 0) {
  const tf = minutes ? `&tf=${minutes}` : '';
  const s = chosenSettings(read(), presets, id => builtins().find(([v]) => v === id)?.[1] || id);
  if (!s) return tf;
  const { symbols, sector_list, start, end, ...cfg } = s;
  return `${tf}&cfg=${encodeURIComponent(JSON.stringify(cfg))}`;
}

/** What each of the two lists shows for a choice: one of them has it, the other stands on its "—" (value ''). A built-in saved under its own name shows as saved. */
export function listValues(value, savedNames, builtinList) {
  const [kind, ...rest] = String(value).split(':');
  const id = rest.join(':');
  if (kind === 'builtin') {
    const label = builtinList.find(([v]) => v === id)?.[1];
    if (label && savedNames.includes(label)) return { saved: `saved:${label}`, builtin: '' };
    if (label) return { saved: '', builtin: value };
  }
  if (kind === 'saved' && savedNames.includes(id)) return { saved: value, builtin: '' };
  return { saved: FIRST, builtin: '' };
}

function show({ saved, builtin }) {
  const now = listValues(read(), presets.map(p => p.name), builtins());
  saved.value = now.saved;
  builtin.value = now.builtin;
}

function options(pair) {
  const opt = (v, text) => new Option(text, v);
  const none = () => { const o = opt('', '—'); o.disabled = true; return o; };
  const names = new Set(presets.map(p => p.name));
  pair.saved.replaceChildren(none(), opt(FIRST, 'All applied strategies'), ...presets.map(p => opt(`saved:${p.name}`, p.name)));
  pair.builtin.replaceChildren(none(), ...builtins().filter(([v, text]) => !names.has(text) && !hidden.includes(v)).map(([v, text]) => opt(`builtin:${v}`, text)));
  show(pair);
}

const pickers = [];
async function loadPresets() {
  try {
    const r = await fetch(`${CONFIG.PROXY_BASE || ''}/api/cpr/presets`, { cache: 'no-store' });
    if (r.ok) {
      const d = await r.json();
      presets = d.presets || [];
      hidden = d.hidden || [];
      if (hidden.some(v => read() === `builtin:${v}`)) localStorage.setItem(KEY, FIRST);
      // the picked saved setting was deleted: back to the default rather than "All applied"
      if (read().startsWith('saved:') && !presets.some(p => `saved:${p.name}` === read())) localStorage.setItem(KEY, FIRST);
    }
  } catch { /* the built-in ones are still offered */ }
  for (const p of pickers) options(p);
}

/** The Indicator page changed something: read the lists again and redraw what shows them. */
export async function refreshStrategies() {
  if (!pickers.length) return;                     // no chart opened yet: it reads them when it opens
  await loadPresets();
  for (const fn of listeners) fn();
}

/** Fill a pair of <select>s (your saved strategies, the built-in ones) and keep every pair on the same choice. */
export function mountStrategyPicker(saved, builtin) {
  if (!saved || !builtin || pickers.some(p => p.saved === saved)) return;
  const pair = { saved, builtin };
  pickers.push(pair);
  options(pair);
  loadPresets().then(() => { for (const fn of listeners) fn(); });
  for (const s of [saved, builtin]) {
    s.addEventListener('focus', loadPresets);
    s.addEventListener('change', () => choose(s.value));
  }
}

export function choose(value) {
  try { localStorage.setItem(KEY, value); } catch { /* not remembered */ }
  for (const p of pickers) show(p);
  for (const fn of listeners) fn();
}

/** The one strategy picked: {name, settings, start} (start: the settings it began with), or null for "All applied". */
export function chosenStrategy() {
  const [kind, ...rest] = read().split(':');
  const id = rest.join(':');
  const label = v => builtins().find(([x]) => x === v)?.[1] || v;
  const saved = kind === 'saved' ? presets.find(p => p.name === id) : kind === 'builtin' ? presets.find(p => p.name === label(id)) : null;
  if (saved) return { name: saved.name, settings: saved.settings, start: builtinSettings(saved.settings.strategy || 'cpr') };
  return kind === 'builtin' && id ? { name: label(id), settings: builtinSettings(id), start: builtinSettings(id) } : null;
}

let defaultValues = null;
/** The backend's default of every setting, read once. */
export async function defaults() {
  if (defaultValues) return defaultValues;
  try {
    const r = await fetch(`${CONFIG.PROXY_BASE || ''}/api/cpr/defaults`);
    if (r.ok) defaultValues = await r.json();
  } catch { /* the form shows only what the strategy sets */ }
  return defaultValues || {};
}

/** Save a strategy's settings under its name. True when a running copy took them over (or none runs). */
export async function savePreset(name, settings) {
  const r = await fetch(`${CONFIG.PROXY_BASE || ''}/api/cpr/presets`, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name, settings }) });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof j.detail === 'string' ? j.detail : 'Could not save.');
  presets = j.presets || presets;
  for (const p of pickers) options(p);
  choose(`saved:${name}`);
  return j.live_updated !== false;
}
