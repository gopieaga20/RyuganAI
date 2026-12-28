'use strict';

import { DOM } from './dom-utils.js';
import { getPrice, _toYahooSym } from './market-data.js';
import { inWatchlist, ownSymbols, listToAddTo } from './symbols.js';

/* ═══════════════════════════════════════════
   MODULE: WATCHLIST MANAGER
   Multi-list watchlist, kept in localStorage.
═══════════════════════════════════════════ */
export const WL = (() => {
  const SK = 'ryugan_wl';
  const DEFAULTS = {
    'Nifty 50': ['NIFTY 50', 'BANK NIFTY', 'SENSEX'],
    'FnO Stocks': ['RELIANCE', 'HDFC BANK', 'INFOSYS', 'TCS', 'ICICI BANK'],
    'Bank Nifty Options': ['BANK NIFTY', 'HDFC BANK', 'ICICI BANK', 'AXISBANK', 'KOTAKBANK'],
  };
  let state = { lists: {}, active: 'Nifty 50' };
  const listeners = [];
  const changed = () => listeners.forEach(fn => fn());      // the list or the symbols in it changed (not a price refresh)

  function load() {
    try {
      const raw = localStorage.getItem(SK);
      if (raw) state = JSON.parse(raw);
      if (!state.lists || Object.keys(state.lists).length === 0) state.lists = { ...DEFAULTS };
    } catch { state = { lists: { ...DEFAULTS }, active: 'Nifty 50' }; }
  }
  function save() { try { localStorage.setItem(SK, JSON.stringify(state)); } catch { /* private mode: lists live for this session only */ } }

  function renderSelect() {
    const sel = document.getElementById('wl-list-select');
    if (!sel) return;
    sel.innerHTML = Object.keys(state.lists).map(name =>
      `<option value="${DOM.esc(name)}" ${name === state.active ? 'selected' : ''}>${DOM.esc(name)}</option>`
    ).join('');
  }

  async function renderItems() {
    const container = document.getElementById('wl-items');
    if (!container || document.getElementById('wl-drawer')?.hidden) return;       // prices are asked for only while the panel is open
    const syms = state.lists[state.active] || [];
    if (syms.length === 0) {
      container.innerHTML = '<div class="empty-state">No symbols. Add one above.</div>';
      return;
    }
    // Show placeholder rows immediately then fill with prices
    container.innerHTML = syms.map((s, i) =>
      `<div class="witem" id="wl-row-${i}" onclick="document.getElementById('wl-drawer').hidden=true;window.switchTab('chart');import('./js/chart-page.js').then(m => m.selectSymbol('${DOM.esc(s)}'))">
        <div><div class="wi-sym">${DOM.esc(s)}</div></div>
        <div class="wi-price" id="wl-price-${i}">...</div>
        <div class="wi-chg" id="wl-chg-${i}" style="font-size:10px;min-width:52px;text-align:right">--</div>
        <button class="btn btn-sm btn-ghost" style="padding:3px 8px;font-size:10px;margin-left:6px"
          onclick="event.stopPropagation();WL.removeSymbol('${DOM.esc(s)}')" title="Remove">\u00d7</button>
      </div>`
    ).join('');

    // Fetch prices concurrently
    await Promise.all(syms.map(async (s, i) => {
      const d = await getPrice(_toYahooSym(s));
      const priceEl = document.getElementById(`wl-price-${i}`);
      const chgEl = document.getElementById(`wl-chg-${i}`);
      if (!priceEl) return;
      if (!d) { priceEl.textContent = '--'; return; }
      const fmt = d.c.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
      const chg = (d.pct >= 0 ? '\u25b2 +' : '\u25bc ') + d.pct.toFixed(2) + '%';
      const col = d.pct >= 0 ? 'var(--clr-green)' : 'var(--clr-red)';
      priceEl.textContent = fmt;
      priceEl.style.color = col;
      if (chgEl) { chgEl.textContent = chg; chgEl.style.color = col; }
    }));
  }

  return {
    init() { load(); renderSelect(); renderItems(); changed(); },

    /** Call `fn` whenever the active list, or what is in it, changes. */
    onChange(fn) { listeners.push(fn); },
    /** Every symbol in the user's own lists (not the server's movers list): the Option chain page offers them. */
    symbols() { return ownSymbols(state.lists); },
    /** Is this symbol in one of the user's own lists? */
    has(sym) { return inWatchlist(ownSymbols(state.lists), sym); },
    /** Add a symbol to the user's own list and show that list. The movers list is replaced every morning, so nothing is added to it. Returns the list's name. */
    add(sym) {
      const name = listToAddTo(state.lists, state.active);
      const list = (state.lists[name] ||= []);
      if (!inWatchlist(list, sym)) list.push(String(sym).trim().toUpperCase());
      state.active = name;
      save(); renderSelect(); renderItems(); changed();
      return name;
    },

    switchList(name) {
      state.active = name;
      save();
      renderItems();
      changed();
    },

    refresh() { renderItems(); },

    /** Replace a list the server fills (today's movers). The first time of a day it also becomes the list that is showing. */
    setList(name, symbols, day) {
      state.lists[name] = [...symbols];
      if (state.filled !== day) { state.filled = day; state.active = name; }
      save(); renderSelect(); renderItems(); changed();
    },

    addSymbol() {
      const inp = document.getElementById('wl-add-sym');
      const sym = (inp?.value || '').trim().toUpperCase();
      if (!sym) return;
      if (!state.lists[state.active]) state.lists[state.active] = [];
      if (!state.lists[state.active].includes(sym)) {
        state.lists[state.active].push(sym);
        save();
      }
      if (inp) inp.value = '';
      renderItems();
      changed();
    },

    removeSymbol(sym) {
      const list = state.lists[state.active];
      if (list) {
        const idx = list.indexOf(sym);
        if (idx > -1) { list.splice(idx, 1); save(); renderItems(); changed(); }
      }
    },

    promptNewList() {
      const name = prompt('Enter watchlist name (e.g. "Nifty CE Options"):');
      if (!name?.trim()) return;
      const clean = name.trim();
      if (!state.lists[clean]) { state.lists[clean] = []; save(); }
      state.active = clean;
      renderSelect();
      renderItems();
      changed();
    },

    deleteList(name) {
      if (Object.keys(state.lists).length <= 1) { alert('Cannot delete the last list.'); return; }
      if (!confirm(`Delete watchlist "${name}"?`)) return;
      delete state.lists[name];
      state.active = Object.keys(state.lists)[0];
      save();
      renderSelect();
      renderItems();
      changed();
    }
  };
})();
