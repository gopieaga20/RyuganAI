'use strict';
/* Collapse / expand for cards marked data-fold="<name>": click the card's header (its first child) or the arrow in it. The choice is remembered
   in this browser. Buttons, switches and other controls in a header keep their own click. */
const KEY = 'ui.folded';

function saved() {
  try { return new Set(JSON.parse(localStorage.getItem(KEY) || '[]')); } catch { return new Set(); }
}

function set(card, folded) {
  card.classList.toggle('folded', folded);
  card.querySelector('.fold-btn')?.setAttribute('aria-expanded', String(!folded));
}

export function initFolds(root = document) {
  const closed = saved();
  for (const card of root.querySelectorAll('[data-fold]')) {
    set(card, closed.has(card.dataset.fold));
    card.firstElementChild.addEventListener('click', e => {
      if (!e.target.closest('.fold-btn') && e.target.closest('button, input, select, label, a')) return;
      const folded = !card.classList.contains('folded'), now = saved();
      set(card, folded);
      now[folded ? 'add' : 'delete'](card.dataset.fold);
      try { localStorage.setItem(KEY, JSON.stringify([...now])); } catch { /* private mode: it just is not remembered */ }
    });
  }
}
