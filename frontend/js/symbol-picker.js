'use strict';
/* One field that searches the three indices with price history and every NSE stock, with its own dropdown list. */

export const INDICES = [{ symbol: 'NIFTY 50', name: 'Nifty 50 index' }, { symbol: 'BANK NIFTY', name: 'Bank Nifty index' }, { symbol: 'SENSEX', name: 'Sensex index' }];
const key = s => String(s || '').toLowerCase().replace(/\s+/g, '');

/** What the list shows for the typed text: symbols starting with it first, then any symbol or company name containing it. Pure. */
export function matches(items, text, limit = 60) {
  const q = key(text);
  if (!q) return items.slice(0, limit);
  const starts = items.filter(i => key(i.symbol).startsWith(q));
  const rest = items.filter(i => !key(i.symbol).startsWith(q) && (key(i.symbol).includes(q) || key(i.name).includes(q)));
  return [...starts, ...rest].slice(0, limit);
}

/** load(): the stocks, read when the list first opens. onPick(symbol): the user chose another one. Returns { value, set }. */
export function createSymbolPicker({ input, list, load, onPick, esc, initial = 'NIFTY 50' }) {
  let chosen = initial, items = INDICES, shown = [], at = 0, loaded = false;
  input.value = chosen;

  const draw = () => {
    list.innerHTML = shown.length
      ? shown.map((i, n) => `<div class="sym-item${n === at ? ' on' : ''}" role="option" aria-selected="${n === at}" data-n="${n}"><b>${esc(i.symbol)}</b><span>${esc(i.name)}</span></div>`).join('')
      : '<div class="sym-none">No match.</div>';
    list.querySelector('.on')?.scrollIntoView({ block: 'nearest' });
  };
  const open = text => {
    shown = matches(items, text); at = 0;
    list.hidden = false; input.setAttribute('aria-expanded', 'true');
    draw();
    if (loaded) return;
    loaded = true;
    load().then(stocks => { items = [...INDICES, ...stocks]; if (!list.hidden) open(input.value === chosen ? '' : input.value); })
      .catch(() => { loaded = false; });
  };
  const close = () => { list.hidden = true; input.setAttribute('aria-expanded', 'false'); input.value = chosen; };
  const pick = symbol => {
    const changed = symbol !== chosen;
    chosen = symbol;
    close();
    if (changed) onPick(symbol);
  };

  input.addEventListener('focus', () => { input.select(); open(''); });
  input.addEventListener('click', () => { if (list.hidden) { input.select(); open(''); } });
  input.addEventListener('input', () => open(input.value));
  input.addEventListener('blur', close);
  input.addEventListener('keydown', e => {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      if (list.hidden) return open('');
      at = Math.max(0, Math.min(shown.length - 1, at + (e.key === 'ArrowDown' ? 1 : -1)));
      draw();
    } else if (e.key === 'Enter') {
      e.preventDefault();
      if (!list.hidden && shown[at]) pick(shown[at].symbol);
    } else if (e.key === 'Escape') close();
  });
  list.addEventListener('mousedown', e => {
    e.preventDefault();                                            // keeps the focus, so blur does not close the list first
    const item = e.target.closest('[data-n]');
    if (item) pick(shown[+item.dataset.n].symbol);
  });

  return { value: () => chosen, set: v => { chosen = v; input.value = v; } };
}
