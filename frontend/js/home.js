'use strict';
/* Dashboard: the Nifty 50 and its stocks as cards with the day's line (backend/nifty50.py). */
import { CONFIG } from './config.js';
import { DOM } from './dom-utils.js';
import { sparkPoints, arrange, tone } from './home-utils.js';

const $ = id => document.getElementById(id);
const REFRESH_MS = 60000;
let data = null, wired = false, loading = false, opener = null;

const num = v => (Number.isFinite(v) ? v.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : '--');
const signed = v => `${v >= 0 ? '+' : ''}${num(v)}`;

function spark(card, height) {
  const { points, base } = sparkPoints(card.line, card.prev_close, 100, height);
  if (!points) return `<div class="hm-spark hm-nodata">no line yet</div>`;
  return `<svg class="hm-spark" viewBox="0 0 100 ${height}" preserveAspectRatio="none" aria-hidden="true">
    ${base == null ? '' : `<line class="hm-base" x1="0" x2="100" y1="${base}" y2="${base}"/>`}<polyline points="${points}"/></svg>`;
}

const change = c => `<span class="hm-chg">${c.change >= 0 ? '▲' : '▼'} ${signed(c.change)} (${signed(c.change_pct)}%)</span>`;

function cardHtml(c, big = false) {
  return `<article class="hm-card ${tone(c.change)}${big ? ' big' : ''}" data-sym="${DOM.esc(c.symbol)}">
    <button type="button" class="hm-open" aria-label="Details of ${DOM.esc(c.name)}">
      <span class="hm-sym">${DOM.esc(c.symbol)}</span><span class="hm-name">${DOM.esc(c.name)}</span>
      <span class="hm-price">${num(c.price)}</span>${change(c)}
    </button>
    ${spark(c, big ? 60 : 36)}
    <button type="button" class="hm-view" data-view="${DOM.esc(c.symbol)}">View chart →</button>
  </article>`;
}

function draw() {
  if (!data) return;
  const list = arrange(data.stocks, $('hm-search').value, $('hm-sort').value);
  DOM.setHtml('hm-index', data.index ? cardHtml(data.index, true) : '');
  DOM.setHtml('hm-grid', list.map(c => cardHtml(c)).join('') || '<p class="hm-empty">No stock matches that search.</p>');
  const up = data.stocks.filter(s => s.change >= 0).length;
  const at = new Date(data.at * 1000).toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata', hour: '2-digit', minute: '2-digit', hour12: false });
  DOM.setText('hm-status', `${up} up · ${data.stocks.length - up} down · updated ${at} IST`);
}

export async function loadHome() {
  wire();
  if (loading) return;
  loading = true;
  try {
    const r = await fetch(`${CONFIG.PROXY_BASE || ''}/api/market/nifty50`, { cache: 'no-store' });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(j.detail || `Prices unavailable (${r.status}).`);
    data = j;
    draw();
  } catch (e) {
    DOM.setText('hm-status', data ? 'Could not refresh the prices: showing the last ones.' : e.message);
  } finally { loading = false; }
}

function find(symbol) {
  return data?.index?.symbol === symbol ? data.index : data?.stocks.find(s => s.symbol === symbol);
}

function showDetail(symbol) {
  const c = find(symbol);
  if (!c) return;
  const row = (label, value) => `<div><dt>${label}</dt><dd>${value}</dd></div>`;
  DOM.setHtml('hm-detail', `<div class="hm-dlg ${tone(c.change)}">
    <h2 id="hm-dlg-title">${DOM.esc(c.name)} <span>${DOM.esc(c.symbol)}</span></h2>
    <div class="hm-dlg-price">${num(c.price)} ${change(c)}</div>
    ${spark(c, 60)}
    <dl>${row('Previous close', num(c.prev_close))}${row('Day high', num(c.high))}${row('Day low', num(c.low))}${row('Volume', c.volume ? c.volume.toLocaleString('en-IN') : '--')}</dl>
    <button type="button" class="btn btn-primary" data-view="${DOM.esc(c.symbol)}">View chart</button>
  </div>`);
  opener = document.activeElement;
  $('hm-modal').hidden = false;
  $('hm-close').focus();
}

function closeDetail() {
  if ($('hm-modal').hidden) return;
  $('hm-modal').hidden = true;
  opener?.focus?.();
}

async function viewChart(symbol) {
  closeDetail();
  const { selectSymbol } = await import('./chart-page.js');
  window.switchTab('chart');
  selectSymbol(symbol);
}

function wire() {
  if (wired) return;
  wired = true;
  $('tab-dash').addEventListener('click', e => {
    const view = e.target.closest('[data-view]');
    if (view) { viewChart(view.dataset.view); return; }
    if (e.target === $('hm-modal') || e.target.closest('#hm-close')) { closeDetail(); return; }
    const card = e.target.closest('.hm-card');
    if (card) showDetail(card.dataset.sym);
  });
  $('hm-search').addEventListener('input', draw);
  $('hm-sort').addEventListener('change', draw);
  document.addEventListener('keydown', e => { if (e.key === 'Escape') closeDetail(); });
  setInterval(() => { if (!document.hidden && $('tab-dash').classList.contains('active')) loadHome(); }, REFRESH_MS);
}
