'use strict';
/* The "Strategy" picker of the Dashboard and Option chain charts: your chosen (or approved) strategies, any saved Backtest setting, or any built-in strategy
   with the settings the Backtest page starts it with. The picked one goes to GET /api/cpr/history as `cfg`; the choice is remembered in this browser. */
import { CONFIG } from './config.js';
import { SLTP_DEFAULTS, SR_SETTINGS, SMC_SETTINGS, LIQ_SETTINGS, EMA_SETTINGS, VWMA_SETTINGS, FIB_SETTINGS, DOC_SETTINGS, DOC_NAMES, isSr } from './backtest-utils.js';

const KEY = 'ryugan_chart_strategy';
const OWN = { smc: SMC_SETTINGS, liq: LIQ_SETTINGS, ema: EMA_SETTINGS, vwma: VWMA_SETTINGS, fib: FIB_SETTINGS, ...Object.fromEntries(Object.keys(DOC_NAMES).map(k => [k, DOC_SETTINGS])) };
const listeners = [];
let presets = [];

const read = () => { try { return localStorage.getItem(KEY) || ''; } catch { return ''; } };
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

const builtins = () => [...document.querySelectorAll('#cbt-strategy option')].filter(o => o.value !== 'vwap_trendline').map(o => [o.value, o.textContent.trim()]);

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
  select.replaceChildren(opt('', 'All approved + my strategies'),
    ...(presets.length ? [group('Saved settings', presets.map(p => [`saved:${p.name}`, p.name]))] : []),
    group('Built-in', builtins().map(([v, text]) => [`builtin:${v}`, text])));
  select.value = value;
  if (select.selectedIndex < 0) select.value = '';
}

const selects = [];
async function loadPresets() {
  try {
    const r = await fetch(`${CONFIG.PROXY_BASE || ''}/api/cpr/presets`, { cache: 'no-store' });
    if (r.ok) presets = (await r.json()).presets || [];
  } catch { /* the built-in ones are still offered */ }
  for (const s of selects) options(s);
}

/** Fill one <select> and keep every one on the same choice. */
export function mountStrategyPicker(select) {
  if (!select || selects.includes(select)) return;
  selects.push(select);
  options(select);
  loadPresets().then(() => { if (read().startsWith('saved:')) for (const fn of listeners) fn(); });
  select.addEventListener('focus', loadPresets);
  select.addEventListener('change', () => {
    try { localStorage.setItem(KEY, select.value); } catch { /* not remembered */ }
    for (const s of selects) if (s !== select) s.value = select.value;
    for (const fn of listeners) fn();
  });
}
