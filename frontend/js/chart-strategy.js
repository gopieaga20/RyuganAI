'use strict';
/* The "Strategy" picker of the Dashboard and Option chain charts: your chosen (or approved) strategies, any saved Backtest setting, or any built-in strategy
   with the settings the Backtest page starts it with. The picked one goes to GET /api/cpr/history as `cfg`; the choice is remembered in this browser. */
import { CONFIG } from './config.js';
import { SLTP_DEFAULTS, SR_SETTINGS, SMC_SETTINGS, LIQ_SETTINGS, EMA_SETTINGS, VWMA_SETTINGS, FIB_SETTINGS, DOC_SETTINGS, DOC_NAMES, isSr } from './backtest-utils.js';

const KEY = 'ryugan_chart_strategy';
const OWN = { smc: SMC_SETTINGS, liq: LIQ_SETTINGS, ema: EMA_SETTINGS, vwma: VWMA_SETTINGS, fib: FIB_SETTINGS, ...Object.fromEntries(Object.keys(DOC_NAMES).map(k => [k, DOC_SETTINGS])) };
const listeners = [];
let presets = [];

const FIRST = 'all';                               // no strategy is picked for you: "All applied strategies" until you choose one
/** A remembered choice, or the first one when there is none. The CPR sweep is no longer offered, so a browser that remembered it starts on "All applied". */
export const cleanChoice = v => (v === null || v === undefined || v === '' || v === 'builtin:cpr' ? FIRST : v);
const read = () => { try { return cleanChoice(localStorage.getItem(KEY)); } catch { return FIRST; } };
export const chosen = read;
export const onStrategyChange = fn => listeners.push(fn);

/** A built-in strategy as the Backtest page first sets it up. The CPR sweep is the installed one: its own defaults. */
export function builtinSettings(strategy) {
  if (strategy === 'cpr') return { strategy };
  return { ...SLTP_DEFAULTS, ...(isSr(strategy) ? SR_SETTINGS : OWN[strategy] || {}), strategy, tf: isSr(strategy) ? 1 : 5 };
}

/** The picked strategy's settings with its name, or null for "my strategies" (also when a saved setting no longer exists). */
export function chosenSettings(value = read(), saved = presets, label = v => v) {
  const [kind, ...rest] = String(value).split(':');
  const id = rest.join(':');
  if (kind === 'builtin' && id) return { ...builtinSettings(id), name: label(id) };
  const p = kind === 'saved' ? saved.find(x => x.name === id) : null;
  return p ? { ...p.settings, name: p.name } : null;
}

const builtins = () => [...document.querySelectorAll('#cbt-strategy option')].filter(o => o.value !== 'vwap_trendline' && o.value !== 'cpr').map(o => [o.value, o.textContent.replace('(installed)', '').trim()]);

/** The extra part of the history request. A saved setting's symbols and dates are not sent. */
export function strategyQuery() {
  const s = chosenSettings(read(), presets, id => builtins().find(([v]) => v === id)?.[1] || id);
  if (!s) return '';
  const { symbols, sector_list, start, end, ...cfg } = s;
  return `&cfg=${encodeURIComponent(JSON.stringify(cfg))}`;
}

function options(select) {
  const value = read(), opt = (v, text) => new Option(text, v, false, v === value);
  const group = (label, items) => {
    const g = document.createElement('optgroup');
    g.label = label;
    g.append(...items.map(([v, text]) => opt(v, text)));
    return g;
  };
  const names = new Set(presets.map(p => p.name));
  select.replaceChildren(opt('all', 'All applied strategies'),
    ...(presets.length ? [group('Saved by you', presets.map(p => [`saved:${p.name}`, p.name]))] : []),
    group('Built-in', builtins().filter(([, text]) => !names.has(text)).map(([v, text]) => [`builtin:${v}`, text])));
  const [kind, ...rest] = value.split(':');                                   // a built-in saved under its own name now shows as saved
  const label = kind === 'builtin' ? builtins().find(([v]) => v === rest.join(':'))?.[1] : null;
  select.value = label && names.has(label) ? `saved:${label}` : value;
  if (select.selectedIndex < 0) select.value = 'all';
}

const selects = [];
async function loadPresets() {
  try {
    const r = await fetch(`${CONFIG.PROXY_BASE || ''}/api/cpr/presets`, { cache: 'no-store' });
    if (r.ok) {
      presets = (await r.json()).presets || [];
      // the picked saved setting was deleted: back to the default rather than "All applied"
      if (read().startsWith('saved:') && !presets.some(p => `saved:${p.name}` === read())) localStorage.setItem(KEY, FIRST);
    }
  } catch { /* the built-in ones are still offered */ }
  for (const s of selects) options(s);
}

/** Fill one <select> and keep every one on the same choice. */
export function mountStrategyPicker(select) {
  if (!select || selects.includes(select)) return;
  selects.push(select);
  options(select);
  loadPresets().then(() => { for (const fn of listeners) fn(); });
  select.addEventListener('focus', loadPresets);
  select.addEventListener('change', () => choose(select.value, select));
}

export function choose(value, from = null) {
  try { localStorage.setItem(KEY, value); } catch { /* not remembered */ }
  for (const s of selects) if (s !== from) s.value = value;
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
  for (const s of selects) options(s);
  choose(`saved:${name}`);
  return j.live_updated !== false;
}
