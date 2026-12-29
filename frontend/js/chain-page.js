'use strict';
/* Option chain page: pick a watchlist symbol and expiry; the stock / index is charted above its at-the-money CE and PE (or a clicked strike), on one timeframe.
   While the market is open the chain is re-read every few seconds and its prices move the charts' last candle; the candles themselves are re-read less often.
   Chain from /api/fo/option-chain, candles from /api/yahoo-chart/<symbol> (contracts from Angel One; nothing here places an order). */
import { CONFIG } from './config.js';
import { DOM } from './dom-utils.js';
import { Scanner } from './scanner.js';
import { WL } from './watchlist.js';
import { toCandles, vwapIst, istParts } from './candles.js';
import { computeChainStats } from './option-chain.js';
import { attachDrawing } from './draw-tools.js';
import { _toYahooSym } from './market-data.js';
import { chainList, atmStrike, followStrike, contractTitle, marketOpen, liveBar } from './chain-utils.js';
import { tradeMarks, createTradeLayer, mergeMarkers } from './trade-marks.js';
import { paperTrades } from './trade-feed.js';
import { createLevelLines, signalMarks, emaLines, vwmaOnCandles } from './day-levels.js';
import { createZoneLayer, zoneBoxes, sweepMarks } from './zone-layer.js';
import { mountStrategyPicker, onStrategyChange, strategyQuery } from './chart-strategy.js';

const $ = id => document.getElementById(id);
const base = () => CONFIG.PROXY_BASE || '';
const IST_SHIFT = 19800;
const TF = { '1m': '5d', '5m': '5d', '15m': '1mo', '1h': '3mo', '1d': '6mo' };
const LIVE_MS = 3000;             // chain prices: two Angel quote calls a time
const CANDLE_MS = 30000;          // candle history is slower and more tightly rate-limited
const HIST_MS = 60000;            // the day's pivots and the strategy signals of the symbol
const TF_MIN = { '1m': 1, '5m': 5, '15m': 15, '1h': 60, '1d': 1440 };
const css = (name, fallback) => getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback;
const num = (v, d = 2) => (Number.isFinite(v) ? v.toLocaleString('en-IN', { minimumFractionDigits: d, maximumFractionDigits: d }) : '--');
const pct = v => (Number.isFinite(v) ? `${v > 0 ? '+' : ''}${v.toFixed(1)}%` : '--');

const state = { und: 'NIFTY', expiry: null, strike: null, tf: '5m', data: null, trades: [], hist: null };     // hist: {und, at, today, trades}
const charts = {};            // { U (the stock / index): {chart, candle, vol, vwap, symbol}, CE: {...}, PE: {...} }
let started = false, chainSeq = 0, polling = false, candlesAt = 0;
const candleSeq = { U: 0, CE: 0, PE: 0 };

/** The Auto-Scanner's symbols, then the ones in the user's own watchlists. */
const symbols = () => chainList([...Scanner.getUniverse(), ...WL.symbols()]);
/** The picked symbol as the user knows it ("NIFTY 50"). */
const undName = () => symbols().find(x => x.und === state.und)?.name || state.und;
const undSymbol = () => _toYahooSym(undName());

function drawSymbols() {
  const list = symbols();
  if (!list.some(x => x.und === state.und)) list.unshift({ name: state.und, und: state.und });
  $('och-syms').innerHTML = list.map(x => `<button type="button" class="och-sym${x.und === state.und ? ' on' : ''}" data-und="${DOM.esc(x.und)}">${DOM.esc(x.name)}</button>`).join('');
}

function pick(und) {
  if (und === state.und) return;
  Object.assign(state, { und, expiry: null, strike: null, data: null });
  drawSymbols();
  loadUnderlying();
  loadChain();
}

async function loadChain(quiet = false) {
  const seq = ++chainSeq;
  if (!quiet) { $('och-table').innerHTML = '<div class="empty-state"><span class="spinr"></span> Loading option chain…</div>'; $('och-head').textContent = ''; }
  let url = `${base()}/api/fo/option-chain?underlying=${encodeURIComponent(state.und)}&strikes=${$('och-depth').value}`;
  if (state.expiry) url += `&expiry=${encodeURIComponent(state.expiry)}`;
  let data = null, error = '';
  try {
    const r = await fetch(url, { cache: 'no-store' });
    const j = await r.json().catch(() => ({}));
    if (r.ok) data = j; else error = j.detail || `Option chain unavailable (${r.status}).`;
  } catch { error = 'Could not reach the backend.'; }
  if (seq !== chainSeq) return;                    // another symbol or expiry was picked meanwhile
  if (!data) {
    if (quiet && state.data) return;
    $('och-table').innerHTML = `<div class="empty-state">${DOM.esc(error)}</div>`;
    $('och-expiry').innerHTML = '';
    for (const side of ['CE', 'PE']) clearChart(side, 'No contract');
    loadUnderlying();
    return;
  }
  if (quiet && !data.rows.some(r => r.ce || r.pe)) return;          // the quotes were refused this time: keep what is shown
  const before = state.strike;
  state.data = data;
  state.expiry = data.expiry;
  if ($('och-follow').checked) state.strike = followStrike(data.rows, data.spot, state.strike);
  else if (!data.rows.some(r => r.strike === state.strike)) state.strike = atmStrike(data.rows, data.spot);
  $('och-expiry').innerHTML = data.expiries.map(e => `<option${e === data.expiry ? ' selected' : ''}>${DOM.esc(e)}</option>`).join('');
  drawTable();
  if (!quiet || state.strike !== before) loadCharts();
  else applyLive();
}

function drawTable() {
  const d = state.data, rows = d.rows, st = computeChainStats(rows), atm = atmStrike(rows, d.spot);
  $('och-head').innerHTML = `<b>${DOM.esc(d.underlying)}</b> spot <b>${num(d.spot)}</b>${st ? ` · PCR <b>${st.pcr.toFixed(2)}</b> · Max pain <b>${num(st.maxPain, 0)}</b>` : ''} <span class="muted">· updated ${new Date().toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata', hour12: false })}</span>`;
  const oi = v => (v ? num(v, 0) : '--');
  const leg = (l, cls) => `<td class="${cls}">${l?.ltp ?? '--'}</td><td class="${l?.change_pct > 0 ? 'up' : l?.change_pct < 0 ? 'down' : ''}">${pct(l?.change_pct)}</td>`;
  const had = $('och-table').querySelector('table');
  const html = `<table class="och-table keep-table"><thead>
    <tr><th colspan="4" class="up">CALLS (CE)</th><th></th><th colspan="4" class="down">PUTS (PE)</th></tr>
    <tr><th>OI</th><th>Volume</th><th>LTP</th><th>Chg</th><th>Strike</th><th>LTP</th><th>Chg</th><th>Volume</th><th>OI</th></tr></thead><tbody>
    ${rows.map(r => `<tr data-strike="${r.strike}" class="${r.strike === state.strike ? 'sel' : ''}${r.strike === atm ? ' atm' : ''}">
      <td>${oi(r.ce?.oi)}</td><td>${oi(r.ce?.volume)}</td>${leg(r.ce, 'ltp')}
      <td class="strike">${num(r.strike, 0)}</td>
      ${leg(r.pe, 'ltp')}<td>${oi(r.pe?.volume)}</td><td>${oi(r.pe?.oi)}</td></tr>`).join('')}
    </tbody></table>`;
  // Same strikes as on screen: change only the cells that differ, so a click is never lost to a redraw.
  const next = document.createElement('div');
  next.innerHTML = html;
  const rowsNow = had ? [...had.querySelectorAll('tbody tr')] : [], rowsNew = [...next.querySelectorAll('tbody tr')];
  if (rowsNow.length !== rowsNew.length || rowsNow.some((tr, i) => tr.dataset.strike !== rowsNew[i].dataset.strike)) { $('och-table').innerHTML = html; return; }
  rowsNow.forEach((tr, i) => {
    tr.className = rowsNew[i].className;
    [...tr.children].forEach((td, k) => {
      const to = rowsNew[i].children[k];
      if (td.textContent !== to.textContent) td.textContent = to.textContent;
      td.className = to.className;
    });
  });
}

/** The chain's latest prices move each chart's last candle (or start the next one) without waiting for the candle history. */
function applyLive() {
  const row = state.data?.rows.find(r => r.strike === state.strike);
  const legs = { U: state.data && { symbol: undSymbol(), ltp: state.data.spot }, CE: row?.ce, PE: row?.pe };
  for (const side of ['U', 'CE', 'PE']) {
    const c = charts[side], leg = legs[side];
    if (!c || !leg?.symbol || c.symbol !== `${leg.symbol}|${state.tf}`) continue;
    const bar = liveBar(c.last, leg.ltp, Date.now(), TF_MIN[state.tf]);
    if (!bar) continue;
    c.last = bar;
    c.candle.update({ time: bar.ts / 1000 + IST_SHIFT, open: bar.o, high: bar.h, low: bar.l, close: bar.c });
    DOM.setText(`och-note-${side.toLowerCase()}`, `${num(bar.c)} · ${istParts(bar.ts).day}`);
  }
}

function makeChart(side) {
  const el = $(`och-chart-${side.toLowerCase()}`);
  if (!window.LightweightCharts) { el.innerHTML = '<div class="empty-state">Chart library failed to load.</div>'; return null; }
  const grid = css('--chart-grid', 'rgba(255,255,255,.05)'), up = css('--up', '#26a69a'), down = css('--down', '#ef5350');
  const chart = LightweightCharts.createChart(el, {
    width: el.clientWidth, height: el.clientHeight,
    layout: { background: { type: 'solid', color: css('--chart-bg', '#0b0f14') }, textColor: css('--chart-text', '#9aa7b4'), fontSize: 11 },
    grid: { vertLines: { color: grid }, horzLines: { color: grid } },
    rightPriceScale: { borderColor: grid, scaleMargins: { top: 0.08, bottom: 0.22 } },
    timeScale: { borderColor: grid, timeVisible: true, secondsVisible: false, rightOffset: 4 },
    crosshair: { mode: 0 },
  });
  const candle = chart.addCandlestickSeries({ upColor: up, downColor: down, borderUpColor: up, borderDownColor: down, wickUpColor: up, wickDownColor: down });
  const vol = chart.addHistogramSeries({ priceFormat: { type: 'volume' }, priceScaleId: 'vol', lastValueVisible: side !== 'U', priceLineVisible: side !== 'U' });     // an index has no volume
  chart.priceScale('vol').applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });
  const vwap = chart.addLineSeries({ color: '#ff8a3d', lineWidth: 2, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
  new ResizeObserver(() => { if (el.clientWidth) chart.applyOptions({ width: el.clientWidth, height: el.clientHeight }); }).observe(el);
  const line = color => chart.addLineSeries({ color, lineWidth: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
  return { chart, candle, vol, vwap, ema9: side === 'U' ? line('#38bdf8') : null, ema21: side === 'U' ? line('#e879f9') : null, vwmaFast: side === 'U' ? line('#2962ff') : null, vwmaSlow: side === 'U' ? line('#f23645') : null, trade: createTradeLayer(chart), lines: side === 'U' ? createLevelLines(candle) : null, zones: side === 'U' ? createZoneLayer(chart, candle) : null, candles: [], draw: attachDrawing(chart, candle, el), symbol: null };
}

/** Your paper trades on one chart: entry, exit and the stop / target lines on a contract's chart; marks on the underlying's (trade-marks.js). */
function paintTrades(side) {
  const c = charts[side];
  if (!c) return;
  const sym = side === 'U' ? undName() : (c.symbol || '').split('|')[0];
  const tm = sym && c.candles.length ? tradeMarks(state.trades, sym, c.candles) : { markers: [], segments: [] };
  c.trade.draw(tm.segments);
  // the symbol's strategy signals: both sides on its own chart, the CE ones on the CE chart, the PE ones on the PE chart (intraday only)
  const hist = state.hist?.und === state.und && state.tf !== '1d' ? state.hist : null;
  const signals = hist && c.candles.length ? signalMarks(hist.trades, c.candles, side === 'U' ? 0 : side === 'CE' ? 1 : -1) : [];
  const zones = side === 'U' && hist && c.candles.length ? hist.zones : [];
  c.zones?.set(zoneBoxes(zones, c.candles));
  c.candle.setMarkers(mergeMarkers(tm.markers, [...signals, ...sweepMarks(zones, c.candles)].sort((a, b) => a.time - b.time)));
  c.lines?.draw(hist && c.candles.length ? hist.today : null);
  const ema = c.ema9 && hist?.kinds?.includes('ema') && c.candles.length ? emaLines(c.candles) : null;
  for (const [series, key] of [[c.ema9, 'fast'], [c.ema21, 'slow']]) series?.setData(ema ? c.candles.map((x, i) => ({ time: x.ts / 1000 + IST_SHIFT, value: ema[key][i] })) : []);
  const vwma = hist && c.candles.length ? vwmaOnCandles(hist.vwma, c.candles) : [];
  for (const [series, key] of [[c.vwmaFast, 'fast'], [c.vwmaSlow, 'slow']]) series?.setData(vwma.map(p => ({ time: p.time, value: p[key] })));
}

/** The day's pivots and the strategy signals of the picked symbol. */
async function loadHistory() {
  const und = state.und, had = state.hist;
  const tf = TF_MIN[state.tf];
  if (had?.und === und && had.tf === tf && Date.now() - had.at < HIST_MS) return;
  state.hist = { und, tf, at: Date.now(), today: had?.und === und ? had.today : null, trades: had?.und === und ? had.trades : [], kinds: had?.und === und ? had.kinds : [], zones: had?.und === und ? had.zones : [], vwma: had?.und === und ? had.vwma : null };
  try {
    const r = await fetch(`${base()}/api/cpr/history?symbol=${encodeURIComponent(undName())}&days=5${strategyQuery(tf)}`, { cache: 'no-store' });
    if (!r.ok) return;
    const d = await r.json();
    if (state.und !== und || TF_MIN[state.tf] !== tf) return;
    state.hist = { und, tf, at: Date.now(), today: d.today || null, trades: d.trades || [], kinds: d.kinds || [], zones: d.zones || [], vwma: d.vwma || null };
    for (const side of ['U', 'CE', 'PE']) paintTrades(side);
  } catch { /* the candles still show */ }
}

async function refreshTrades() {
  state.trades = await paperTrades();
  for (const side of ['U', 'CE', 'PE']) paintTrades(side);
}

function clearChart(side, text) {
  candleSeq[side]++;
  const c = charts[side];
  if (c) { c.candle.setData([]); c.vol.setData([]); c.vwap.setData([]); c.draw.setSymbol(''); c.symbol = null; c.last = null; c.busy = null; c.candles = []; paintTrades(side); }
  DOM.setText(`och-title-${side.toLowerCase()}`, side === 'U' ? undName() : side);
  DOM.setText(`och-note-${side.toLowerCase()}`, text);
}

async function loadChart(side, symbol, quiet) {
  const c = (charts[side] ||= makeChart(side));
  if (!c) return;
  const id = side.toLowerCase(), key = `${symbol}|${state.tf}`, same = c.symbol === key;
  if (quiet && c.busy === key) return;          // a slow history request must not be thrown away by the next one
  if (!same) clearChart(side, 'Loading…');
  const seq = ++candleSeq[side];
  c.busy = key;
  if (!same) setTimeout(() => { if (seq === candleSeq[side] && c.busy === key) DOM.setText(`och-note-${id}`, 'Waiting for the broker (it limits chart requests)…'); }, 6000);
  DOM.setText(`och-title-${id}`, side === 'U' ? undName() : contractTitle(symbol));
  let candles = [], error = '';
  try {
    const r = await fetch(`${base()}/api/yahoo-chart/${encodeURIComponent(symbol)}?interval=${state.tf}&range=${TF[state.tf]}`, { cache: 'no-store' });
    const j = await r.json().catch(() => ({}));
    if (r.ok) candles = toCandles(j); else error = j.detail || `No candles (${r.status}).`;
  } catch { error = 'Could not reach the backend.'; }
  if (seq !== candleSeq[side]) return;
  c.busy = null;
  if (!candles.length) { if (!(quiet && same)) DOM.setText(`och-note-${id}`, error || 'No candles for this contract yet.'); return; }
  const t = x => x.ts / 1000 + IST_SHIFT;
  c.candle.setData(candles.map(x => ({ time: t(x), open: x.o, high: x.h, low: x.l, close: x.c })));
  c.vol.setData(candles.map(x => ({ time: t(x), value: x.v || 0, color: x.c >= x.o ? 'rgba(38,166,154,.45)' : 'rgba(239,83,80,.45)' })));
  const v = state.tf === '1d' ? [] : vwapIst(candles);
  c.vwap.setData(v.length ? candles.map((x, i) => (Number.isFinite(v[i]) ? { time: t(x), value: v[i] } : { time: t(x) })) : []);
  c.draw.setSymbol(symbol);
  c.symbol = key;
  c.candles = candles;
  paintTrades(side);
  refreshTrades();
  loadHistory();
  if (!same) {                                   // another contract trades at another price: show its latest bars at its own scale
    const bars = Math.min(180, Math.max(60, Math.round($(`och-chart-${id}`).clientWidth / 6)));      // as many as the chart's width keeps readable
    c.chart.timeScale().setVisibleLogicalRange({ from: Math.max(0, candles.length - bars), to: candles.length + 4 });
    c.chart.priceScale('right').applyOptions({ autoScale: true });     // a dragged price axis would otherwise stay where it was
  }
  const last = candles[candles.length - 1];
  c.last = last;
  DOM.setText(`och-note-${id}`, `${num(last.c)} · ${istParts(last.ts).day}`);
  applyLive();
}

const loadUnderlying = (quiet = false) => loadChart('U', undSymbol(), quiet);

function loadCharts(quiet = false) {
  candlesAt = Date.now();
  loadUnderlying(quiet);
  const row = state.data?.rows.find(r => r.strike === state.strike);
  for (const side of ['CE', 'PE']) {
    const leg = row?.[side.toLowerCase()];
    if (leg?.symbol) loadChart(side, leg.symbol, quiet);
    else clearChart(side, 'No quote for this contract');
  }
}

/** One chart over the whole page (null: back to the three). The timeframe buttons go with it, so they can still be used there. */
let tfHome = null;
function setFull(card) {
  const was = document.querySelector('#tab-chain .card.full');
  if (was) { was.classList.remove('full'); const b = was.querySelector('.och-full-btn'); b.textContent = '⛶'; b.title = 'Full screen (Esc to close)'; }
  const tf = $('och-tf');
  if (card) {
    tfHome ||= { parent: tf.parentElement, next: tf.nextElementSibling };
    card.querySelector('.och-title').insertBefore(tf, card.querySelector('.och-right'));
    card.classList.add('full');
    const b = card.querySelector('.och-full-btn'); b.textContent = '✕'; b.title = 'Close full screen (Esc)';
    window.scrollTo(0, 0);
  } else if (tfHome) tfHome.parent.insertBefore(tf, tfHome.next);
  document.body.classList.toggle('chart-full-open', !!card);
}
export const closeChainFull = () => { if (document.querySelector('#tab-chain .card.full')) setFull(null); };

/** Live while the page is on screen and the market is open. */
async function tick() {
  if (polling || !state.data || document.hidden || !$('tab-chain')?.classList.contains('active') || !marketOpen(Date.now())) return;
  polling = true;
  try {
    await loadChain(true);
    refreshTrades();
    if (Date.now() - candlesAt >= CANDLE_MS) loadCharts(true);
  } finally { polling = false; }
}

export function openChainPage() {
  drawSymbols();
  if (!started) {
    started = true;
    WL.onChange(drawSymbols);
    for (const b of document.querySelectorAll('#tab-chain .och-full-btn')) b.onclick = () => { const card = b.closest('.card'); setFull(card.classList.contains('full') ? null : card); };
    document.addEventListener('keydown', e => { if (e.key === 'Escape') closeChainFull(); });
    $('och-syms').onclick = e => { const b = e.target.closest('.och-sym'); if (b) pick(b.dataset.und); };
    $('och-follow').onchange = () => {
      if (!$('och-follow').checked || !state.data) return;
      state.strike = atmStrike(state.data.rows, state.data.spot);
      drawTable();
      loadCharts();
    };
    mountStrategyPicker($('och-strategy'), $('och-strategy-default'));
    onStrategyChange(() => { state.hist = null; for (const side of ['U', 'CE', 'PE']) paintTrades(side); loadHistory(); });
    $('och-expiry').onchange = () => { state.expiry = $('och-expiry').value; state.strike = null; loadChain(); };
    $('och-depth').onchange = () => loadChain();
    $('och-refresh').onclick = () => { loadChain(true); loadCharts(true); };
    $('och-tf').onclick = e => {
      const b = e.target.closest('button[data-tf]');
      if (!b) return;
      state.tf = b.dataset.tf;
      for (const x of $('och-tf').children) x.classList.toggle('on', x === b);
      loadCharts();
    };
    $('och-table').onclick = e => {
      const tr = e.target.closest('tr[data-strike]');
      if (!tr) return;
      state.strike = Number(tr.dataset.strike);
      $('och-follow').checked = state.strike === atmStrike(state.data.rows, state.data.spot);
      for (const x of tr.parentElement.children) x.classList.toggle('sel', x === tr);
      loadCharts();
    };
    setInterval(tick, LIVE_MS);
    loadUnderlying();
    loadChain();
  } else if (!state.data) loadChain();
}
