'use strict';
/* Candlestick chart with timeframe buttons, volume and bar replay (lightweight-charts v4). No strategy is installed, so nothing else is drawn. */
import { yahooFetch, _toYahooSym } from './market-data.js';
import { subscribeLivePrices } from './ws-prices.js';
import { toCandles } from './candles.js';
import { CHART_TF } from './timeframes.js';

const IST_SHIFT = 19800;   // lightweight-charts draws UTC; shift so the axis reads IST

export const CHART_OVERLAYS = [
  { id: 'vol', label: 'Volume', on: true },
];

const css = (name, fallback) => getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback;

export const ChartView = (() => {
  let main = null, el = null;
  let candleS = null, volS = null;
  let state = { sym: null, tf: CHART_TF[2], candles: [], overlays: Object.fromEntries(CHART_OVERLAYS.map(o => [o.id, o.on])) };
  let unsub = null, loadSeq = 0, onData = null;
  let legendEl = null, idxByTime = new Map();
  let autoMarks = [];            // [{ts, call}] where the auto-trader placed an order for this symbol
  // bar replay: the chart shows candles [0..idx] only, as if the market were at that moment
  const replay = { on: false, idx: 0, playing: false, speed: 1, timer: null, cb: null };
  const cur = () => (replay.on ? state.candles.slice(0, replay.idx + 1) : state.candles);

  function chartOptions(height) {
    const bg = css('--chart-bg', '#0b0f14'), tx = css('--chart-text', '#9aa7b4'), gr = css('--chart-grid', 'rgba(255,255,255,.05)');
    return {
      height,
      layout: { background: { type: 'solid', color: bg }, textColor: tx, fontFamily: 'DM Mono, monospace', fontSize: 11 },
      grid: { vertLines: { color: gr }, horzLines: { color: gr } },
      rightPriceScale: { borderColor: gr, minimumWidth: 78, scaleMargins: { top: 0.06, bottom: 0.2 } },
      timeScale: { borderColor: gr, timeVisible: true, secondsVisible: false, rightOffset: 6 },
      crosshair: { mode: 0 },
    };
  }

  function init(chartEl, dataCb) {
    if (!window.LightweightCharts) { chartEl.innerHTML = '<div class="empty-cell">Chart library failed to load (check your internet connection).</div>'; return false; }
    el = chartEl; onData = dataCb || null;
    main = LightweightCharts.createChart(el, { ...chartOptions(el.clientHeight || 420), width: el.clientWidth });
    buildSeries();
    el.style.position = 'relative';
    legendEl = document.createElement('div');
    legendEl.className = 'ch-legend';
    el.appendChild(legendEl);
    main.subscribeCrosshairMove(param => {
      const i = param && param.time != null ? idxByTime.get(param.time) : undefined;
      updateLegend(i ?? cur().length - 1);
    });
    main.subscribeClick(param => {
      if (!replay.on || param.time == null) return;
      const i = state.candles.findIndex(c => t(c) === param.time);
      if (i >= 30) { playReplay(false); setReplayIdx(i); }
    });
    new ResizeObserver(resize).observe(el);
    window.addEventListener('resize', resize);
    return true;
  }

  /** Fit both charts to their containers (also called explicitly after layout changes such as full view). */
  function resize() {
    if (!main || !el) return;
    main.applyOptions({ width: el.clientWidth, height: el.clientHeight });
  }

  function buildSeries() {
    const up = css('--up', '#26a69a'), down = css('--down', '#ef5350');
    candleS = main.addCandlestickSeries({ upColor: up, downColor: down, borderUpColor: up, borderDownColor: down, wickUpColor: up, wickDownColor: down });
    volS = main.addHistogramSeries({ priceFormat: { type: 'volume' }, priceScaleId: 'vol' });
    main.priceScale('vol').applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });
  }

  const t = c => c.ts / 1000 + IST_SHIFT;

  function render() {
    const cs = cur(), o = state.overlays;
    if (!cs.length) { clearAll(); return; }
    candleS.setData(cs.map(c => ({ time: t(c), open: c.o, high: c.h, low: c.l, close: c.c })));
    const upC = css('--up-soft', 'rgba(38,166,154,.45)'), dnC = css('--down-soft', 'rgba(239,83,80,.45)');
    volS.setData(o.vol ? cs.map(c => ({ time: t(c), value: c.v || 0, color: c.c >= c.o ? upC : dnC })) : []);
    idxByTime = new Map(cs.map((c, i) => [t(c), i]));
    main.applyOptions({ height: el.clientHeight });
    drawMarkers();
    updateLegend(cs.length - 1);
  }

  /** Remove everything drawn for the previous symbol, so nothing stale can stretch the price scale. */
  function clearAll() {
    candleS.setData([]); volS.setData([]);
    candleS.setMarkers([]);
    idxByTime = new Map();
    updateLegend(-1);
  }

  const n2 = (v, d = 2) => (Number.isFinite(v) ? v.toLocaleString('en-IN', { minimumFractionDigits: d, maximumFractionDigits: d }) : '--');
  function updateLegend(i) {
    if (!legendEl) return;
    const cs = cur();
    if (!cs.length || i < 0 || i >= cs.length) { legendEl.innerHTML = state.loading ? `<span class="lg-load">Loading ${state.sym || ''}…</span>` : ''; return; }
    const c = cs[i], prev = i > 0 ? cs[i - 1].c : c.o, chg = (c.c - prev) / prev * 100, up = c.c >= c.o;
    const v = c.v ? (c.v >= 1e7 ? (c.v / 1e7).toFixed(2) + 'Cr' : c.v >= 1e5 ? (c.v / 1e5).toFixed(2) + 'L' : c.v >= 1e3 ? (c.v / 1e3).toFixed(1) + 'K' : c.v) : '';
    const when = new Date(c.ts).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', hour12: false, day: '2-digit', month: 'short', hour: state.tf.intraday ? '2-digit' : undefined, minute: state.tf.intraday ? '2-digit' : undefined, year: state.tf.intraday ? undefined : '2-digit' });
    let h = `<span class="lg-t">${when}</span><span>O <b>${n2(c.o)}</b></span><span>H <b>${n2(c.h)}</b></span><span>L <b>${n2(c.l)}</b></span>` +
      `<span>C <b class="${up ? 'lg-up' : 'lg-dn'}">${n2(c.c)}</b></span><span class="${chg >= 0 ? 'lg-up' : 'lg-dn'}">${chg >= 0 ? '+' : ''}${chg.toFixed(2)}%</span>` + (v ? `<span>Vol <b>${v}</b></span>` : '');
    legendEl.innerHTML = h;
  }

  /** Show the most recent bars, with the price axis auto-fitted to them (a manual price-scale drag turns autoscale off). */
  function fit() {
    const n = cur().length;
    if (!main || !n) return;
    const bars = state.tf.intraday ? 150 : 180;
    main.timeScale().setVisibleLogicalRange({ from: Math.max(0, n - bars), to: n + 6 });
    main.priceScale('right').applyOptions({ autoScale: true });
  }

  /** Switching symbol: drop the old chart at once instead of leaving it up while the new data downloads. */
  function reset(sym) {
    if (!main) return;
    stopReplay(false);
    state.sym = sym; state.candles = []; state.loading = true;
    clearAll();
    if (unsub) { unsub(); unsub = null; }
  }

  /** The auto-trader's orders: each pinned to the last candle that started at or before its signal candle. */
  function drawMarkers() {
    const cs = cur(), marks = [];
    for (const m of autoMarks) {
      let lo = 0, hi = cs.length - 1, at = -1;
      while (lo <= hi) { const mid = (lo + hi) >> 1; if (cs[mid].ts <= m.ts) { at = mid; lo = mid + 1; } else hi = mid - 1; }
      if (at < 0 || m.ts - cs[at].ts > 24 * 3600e3) continue;
      const ce = m.call === 'BUY CE';
      marks.push({ time: t(cs[at]), position: ce ? 'belowBar' : 'aboveBar', shape: 'square', color: '#f5c542', text: 'AUTO ' + (ce ? 'CE' : 'PE'), size: 2 });
    }
    marks.sort((a, b) => a.time - b.time);
    candleS.setMarkers(marks.slice(-160));
  }

  async function load(sym, tfKey) {
    if (!main) return;
    state.sym = sym;
    if (tfKey) state.tf = CHART_TF.find(x => x.key === tfKey) || state.tf;
    const seq = ++loadSeq;
    reset(sym);
    const j = await yahooFetch(_toYahooSym(sym), state.tf.interval, state.tf.range);
    if (seq !== loadSeq) return;                       // a newer request replaced this one
    state.loading = false;
    state.candles = toCandles(j);
    render();
    fit();
    if (onData) onData(state.candles, state.tf, state.sym);
    startLive();
    return state.candles.length;
  }

  function startLive() {
    if (unsub) { unsub(); unsub = null; }
    if (!state.sym || !state.tf.intraday) return;
    const key = _toYahooSym(state.sym);
    unsub = subscribeLivePrices([key], prices => {
      const p = prices[key]; const cs = state.candles;
      if (replay.on || p == null || !cs.length) return;
      const last = cs[cs.length - 1];
      last.c = p; last.h = Math.max(last.h, p); last.l = Math.min(last.l, p);
      candleS.update({ time: t(last), open: last.o, high: last.h, low: last.l, close: last.c });
    });
  }

  /* ───────────── bar replay ───────────── */
  const MIN_REPLAY = 60;                       // replay starts after 60 candles
  function emitReplay() {
    if (replay.cb) replay.cb({ on: replay.on, idx: replay.idx, total: state.candles.length, playing: replay.playing, speed: replay.speed, candle: state.candles[replay.idx] || null });
  }
  function startReplay(from) {
    const n = state.candles.length;
    if (n <= MIN_REPLAY + 1) return false;
    replay.on = true; replay.playing = false;
    replay.idx = Math.min(n - 2, Math.max(MIN_REPLAY, from ?? n - 80));
    render(); main.timeScale().scrollToRealTime(); emitReplay();
    return true;
  }
  function stopReplay(redraw = true) {
    if (replay.timer) { clearInterval(replay.timer); replay.timer = null; }
    const was = replay.on;
    replay.on = false; replay.playing = false;
    if (was) { if (redraw) { render(); main.timeScale().fitContent(); } emitReplay(); }
  }
  function setReplayIdx(i) {
    if (!replay.on) return;
    replay.idx = Math.max(MIN_REPLAY, Math.min(state.candles.length - 1, Math.round(i)));
    render(); emitReplay();
  }
  function stepReplay(d = 1) {
    if (!replay.on) return;
    const next = replay.idx + d;
    if (next >= state.candles.length) { playReplay(false); return; }
    setReplayIdx(next);
  }
  function playReplay(on) {
    if (replay.timer) { clearInterval(replay.timer); replay.timer = null; }
    replay.playing = !!on && replay.on;
    if (replay.playing) {
      if (replay.idx >= state.candles.length - 1) replay.idx = MIN_REPLAY;     // restart from the beginning at the end
      replay.timer = setInterval(() => stepReplay(1), Math.max(60, 1000 / replay.speed));
    }
    emitReplay();
  }
  function setReplaySpeed(x) { replay.speed = x; if (replay.playing) playReplay(true); else emitReplay(); }

  function setAutoMarks(list) { autoMarks = list || []; if (main) drawMarkers(); }

  function setOverlay(id, on) { state.overlays[id] = on; render(); }
  function applyTheme() {
    if (!main) return;
    main.applyOptions(chartOptions(el.clientHeight));
    const up = css('--up', '#26a69a'), down = css('--down', '#ef5350');
    candleS.applyOptions({ upColor: up, downColor: down, borderUpColor: up, borderDownColor: down, wickUpColor: up, wickDownColor: down });
    render();
  }

  return {
    init, load, reset, fit, refresh: () => { if (main) render(); }, setOverlay, setAutoMarks, applyTheme, resize,
    startReplay, stopReplay, setReplayIdx, stepReplay, playReplay, setReplaySpeed,
    onReplay(cb) { replay.cb = cb; },
    visible: cur,
    get replaying() { return replay.on; },
    get state() { return state; }, get ready() { return !!main; },
  };
})();
