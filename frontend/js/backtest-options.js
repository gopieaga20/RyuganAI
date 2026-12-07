'use strict';
/* The contract picker of the Backtest page's "Option chain" tab ("strategy on the option's chart"): underlying, expiry, strike and CE / PE.
   Expiries and strikes come from /api/fo/option-chain, so only contracts that are still listed can be picked. */
import { CONFIG } from './config.js';
import { DOM } from './dom-utils.js';
import { Scanner } from './scanner.js';
import { chainList, atmStrike } from './chain-utils.js';
import { contractsFor } from './backtest-utils.js';

const $ = id => document.getElementById(id);
let rows = [], seq = 0, loadedFor = '';

const note = (t, bad = false) => { const e = $('cbt-opt-note'); e.textContent = t; e.style.color = bad ? 'var(--down)' : ''; };

async function load(expiry = '') {
  const my = ++seq, und = $('cbt-opt-und').value, keep = +$('cbt-opt-strike').value;
  rows = [];
  $('cbt-opt-strike').innerHTML = '';
  note('Loading the option chain…');
  let data = null, error = '';
  try {
    const url = `${CONFIG.PROXY_BASE || ''}/api/fo/option-chain?underlying=${encodeURIComponent(und)}&strikes=20${expiry ? `&expiry=${encodeURIComponent(expiry)}` : ''}`;
    const r = await fetch(url, { cache: 'no-store' });
    const j = await r.json().catch(() => ({}));
    if (r.ok) data = j; else error = j.detail || `Option chain unavailable (${r.status}).`;
  } catch { error = 'Could not reach the backend.'; }
  if (my !== seq) return;                          // another underlying or expiry was picked meanwhile
  if (!data) { loadedFor = ''; note(error, true); return; }
  rows = data.rows;
  loadedFor = und;
  $('cbt-opt-expiry').innerHTML = data.expiries.map(e => `<option${e === data.expiry ? ' selected' : ''}>${DOM.esc(e)}</option>`).join('');
  const pick = rows.some(r => r.strike === keep) ? keep : atmStrike(rows, data.spot);
  $('cbt-opt-strike').innerHTML = rows.map(r => `<option value="${r.strike}"${r.strike === pick ? ' selected' : ''}>${r.strike}${r.strike === atmStrike(rows, data.spot) ? ' (ATM)' : ''}</option>`).join('');
  note(Number.isFinite(data.spot) ? `${und} is at ${data.spot.toLocaleString('en-IN')} now.` : '');
}

export const ContractPicker = {
  /** `symbols`: the Backtest page's preset symbols; the watchlist is added. Loads the chain the first time it is shown. */
  open(symbols) {
    const sel = $('cbt-opt-und'), had = sel.value;
    const list = chainList([...symbols, 'SENSEX', ...Scanner.getUniverse()]);
    sel.innerHTML = list.map(x => `<option value="${DOM.esc(x.und)}">${DOM.esc(x.name)}</option>`).join('');
    sel.value = list.some(x => x.und === had) ? had : 'NIFTY';
    sel.onchange = () => { $('cbt-opt-expiry').innerHTML = ''; $('cbt-opt-strike').innerHTML = ''; load(); };
    $('cbt-opt-expiry').onchange = () => load($('cbt-opt-expiry').value);
    if (loadedFor !== sel.value) load();
  },
  /** The option symbols to test (one for CE or PE, two for both); empty while the chain is not there. */
  contracts() { return contractsFor(rows, +$('cbt-opt-strike').value, $('cbt-opt-side').value); },
};
