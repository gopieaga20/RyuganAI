'use strict';
/* Dashboard: the Nifty 50 and its stocks as cards with the day's line (backend/nifty50.py). */
import { CONFIG } from './config.js';
import { DOM } from './dom-utils.js';
import { sparkPoints, arrange, tone, sides, candleSvg, withPrice } from './home-utils.js';

const $ = id => document.getElementById(id);
const REFRESH_MS = 60000, TICK_MS = 3000;
let drawnAt = 0, signalsAt = 0, chartsLoading = false;
let data = null, signals = {}, wired = false, loading = false, opener = null, retry = null;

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

const levelsOf = s => (s.bias === 'BULLISH' ? [['Support 1', s.S1, 's'], ['Resistance 1', s.R1, 'r'], ['Resistance 2', s.R2, 'r']]
  : [['Resistance 1', s.R1, 'r'], ['Support 1', s.S1, 's'], ['Support 2', s.S2, 's']]);
const linesOf = s => levelsOf(s).map(([label, value, cls]) => ({ name: label[0] + label.slice(-1), value, cls }));

/** A stock's card: bias, how many of the five checks agree, the candles and the levels. Without candles yet it shows the day's line. */
function stockHtml(c, index = false) {
  const s = c.signal;
  if (!s) return cardHtml(c, index);
  const bull = s.bias === 'BULLISH';
  const levels = levelsOf(s);
  const lines = linesOf(s);
  const at = s.stop != null && s.target != null ? Math.min(100, Math.max(0, ((c.price - s.stop) / (s.target - s.stop)) * 100)) : null;
  const item = (label, value, cls = '') => `<div class="${cls}"><dt>${label}</dt><dd>${value}</dd></div>`;
  return `<article class="sk ${bull ? 'bull' : 'bear'}${index ? ' index' : ''}" data-sym="${DOM.esc(c.symbol)}">
    <header class="sk-top">
      <button type="button" class="hm-open sk-id" aria-label="Details of ${DOM.esc(c.name)}"><span class="sk-sym">${DOM.esc(c.symbol)}</span><span class="hm-name">${DOM.esc(c.name)}</span></button>
      <span class="sk-badge">${s.bias}</span>
      <span class="sk-score" style="--p:${s.agree * 20}" title="${s.agree} of 5 checks agree">${s.agree}/5</span>
    </header>
    <div class="sk-move">
      <span class="sk-pct">${signed(c.change_pct)}%</span>
      <span class="sk-price">${index ? '' : '₹'}${num(c.price)} <b>${signed(c.change)}</b></span>
    </div>
    <div class="sk-plot">${(index ? candleSvg(s, lines, 900, 230) : candleSvg(s, lines)) || spark(c, 60)}</div>
    <dl class="sk-levels">
      ${levels.map(([label, value, cls]) => item(label, `<span class="${cls}">${num(value)}</span>`)).join('')}
      ${item('Zone', s.zone ? `${num(s.zone[0])} – ${num(s.zone[1])}` : '--', 'wide')}
      ${item(s.risk_pct == null ? 'R:R' : `Risk ${s.risk_pct.toFixed(2)}%`, s.rr == null ? '--' : `1:${s.rr.toFixed(1)}`)}
    </dl>
    <div class="sk-bar">${at == null ? '' : `<i style="left:${at.toFixed(1)}%"></i>`}</div>
  </article>`;
}

function draw() {
  if (!data) return;
  const list = arrange(data.stocks.map(c => ({ ...c, signal: signals[c.symbol] })), $('hm-search').value, $('hm-sort').value);
  DOM.setHtml('hm-index', data.index ? stockHtml({ ...data.index, signal: signals[data.index.symbol] }, true) : '');
  const section = (cls, title, cards) => (cards.length ? `<section class="sk-group ${cls}"><h2 class="sk-head">${title} <span>${cards.length}</span></h2><div class="sk-cards">${cards.map(c => stockHtml(c)).join('')}</div></section>` : '');
  const [bull, bear] = sides(list);
  const split = data.stocks.some(s => signals[s.symbol]);
  $('hm-grid').classList.toggle('sk-split', split);
  DOM.setHtml('hm-grid', !list.length ? '<p class="hm-empty">No stock matches that search.</p>'
    : split ? section('bull', 'Bullish', bull) + section('bear', 'Bearish', bear) : list.map(c => cardHtml(c)).join(''));
  $('hm-legend').hidden = !Object.keys(signals).length;
  drawnAt = Date.now();
  status();
}

function status() {
  const up = data.stocks.filter(s => s.change >= 0).length;
  const at = new Date(data.at * 1000).toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata', hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false });
  DOM.setText('hm-status', `${up} up · ${data.stocks.length - up} down · updated ${at} IST · ${data.live ? `prices from ${data.live}` : 'prices from Yahoo, may lag'}${chartsLoading ? ` · loading charts, ${Object.keys(signals).length} ready` : ''}`);
}

/** New prices written into the cards that are there, so nothing jumps between the minute's redraws. */
function tick() {
  for (const c of [data.index, ...data.stocks]) {
    const el = c && $('tab-dash').querySelector(`[data-sym="${CSS.escape(c.symbol)}"]`);
    if (!el) continue;
    const put = (sel, html) => { const t = el.querySelector(sel); if (t && t.innerHTML !== html) t.innerHTML = html; };
    const s = signals[c.symbol];
    if (!s) {
      put('.hm-price', num(c.price));
      put('.hm-chg', `${c.change >= 0 ? '▲' : '▼'} ${signed(c.change)} (${signed(c.change_pct)}%)`);
      continue;
    }
    const index = c === data.index;
    put('.sk-pct', `${signed(c.change_pct)}%`);
    put('.sk-price', `${index ? '' : '₹'}${num(c.price)} <b>${signed(c.change)}</b>`);
    const dot = el.querySelector('.sk-bar i');
    if (dot && s.stop != null && s.target != null) dot.style.left = `${Math.min(100, Math.max(0, ((c.price - s.stop) / (s.target - s.stop)) * 100)).toFixed(1)}%`;
    if (data.open) put('.sk-plot', (index ? candleSvg(withPrice(s, c.price), linesOf(s), 900, 230) : candleSvg(withPrice(s, c.price), linesOf(s))) || spark(c, 60));
  }
  status();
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
    if (Date.now() - drawnAt >= REFRESH_MS) draw(); else tick();
  } catch (e) {
    DOM.setText('hm-status', data ? 'Could not refresh the prices: showing the last ones.' : e.message);
  } finally { loading = false; }
  if (Date.now() - signalsAt >= REFRESH_MS) loadSignals();
}

/** The candles and levels behind the cards. The server works them out in the background, so ask again shortly while it is at it. */
async function loadSignals() {
  clearTimeout(retry);
  signalsAt = Date.now();
  try {
    const r = await fetch(`${CONFIG.PROXY_BASE || ''}/api/market/signals`, { cache: 'no-store' });
    const j = r.ok ? await r.json() : null;
    if (!j) return;
    signals = j.stocks;
    chartsLoading = j.loading;
    draw();
    if (j.loading) retry = setTimeout(() => { if ($('tab-dash').classList.contains('active')) loadSignals(); }, 3000);
  } catch { /* the price cards stay */ }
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
    const card = e.target.closest('.hm-card, .sk');
    if (card) showDetail(card.dataset.sym);
  });
  $('hm-search').addEventListener('input', draw);
  $('hm-sort').addEventListener('change', draw);
  document.addEventListener('keydown', e => { if (e.key === 'Escape') closeDetail(); });
  setInterval(() => {                                   // every few seconds while the market is open, else once a minute
    if (document.hidden || !$('tab-dash').classList.contains('active')) return;
    if (data?.open || Date.now() - drawnAt >= REFRESH_MS) loadHome();
  }, TICK_MS);
}
