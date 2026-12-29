'use strict';
/* Candlestick chart with timeframe buttons, volume and bar replay (lightweight-charts v4), plus the CPR sweep strategy's levels and trades
   (backend/cpr_sweep.py via GET /api/cpr/history: the same rules as the paper test, so the chart cannot disagree with it; on the Nifty, while a saved
   strategy runs live (backend/strategy_live.py), the trades are that strategy's). */
import { yahooFetch, _toYahooSym } from './market-data.js';
import { subscribeLivePrices } from './ws-prices.js';
import { toCandles, vwapIst, istParts, resample } from './candles.js';
import { CONFIG } from './config.js';
import { CHART_TF, DEFAULT_TF } from './timeframes.js';
import { attachDrawing } from './draw-tools.js';
import { tradeMarks, createTradeLayer } from './trade-marks.js';
import { paperTrades } from './trade-feed.js';
import { createLevelLines, levelsOfDay, signalMarks, emaLines, vwmaOnCandles } from './day-levels.js';
import { createZoneLayer, zoneBoxes, sweepMarks } from './zone-layer.js';
import { createTradeBox, pickTrade, roomFor } from './trade-box.js';
import { strategyQuery, chosen } from './chart-strategy.js';
import { indicatorMarks } from './indicator-marks.js';

const CHART_MINUTES = { '1m': 1, '3m': 3, '5m': 5, '15m': 15, '1h': 60 };
const IST_SHIFT = 19800;   // lightweight-charts draws UTC; shift so the axis reads IST

export const CHART_OVERLAYS = [
  { id: 'pivots', label: 'S2 S1 P R1 R2',     on: true },
  { id: 'cpr',    label: 'CPR',               on: true },
  { id: 'levels', label: 'Prev day H/L',      on: true },
  { id: 'vwap',   label: 'VWAP',              on: true },
  { id: 'ema',    label: 'EMA 9/21',          on: false },
  { id: 'ind',    label: 'Indicator signals', on: true },
  { id: 'trades', label: 'Trades',           on: true },
  { id: 'vol',    label: 'Volume',            on: true },
];

const css = (name, fallback) => getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback;

export const ChartView = (() => {
  let main = null, el = null;
  let tradeBox = null;                     // S8's latest trade: entry, stop and targets
  let zoneLayer = null;                    // the order block strategy's boxes
  let candleS = null, volS = null, drawing = null, dayLines = null;     // dayLines: today's S2, S1, P, R1, R2
  let lv = {};                   // CPR level line series (step lines, one value per session)
  let state = { sym: null, tf: CHART_TF.find(x => x.key === DEFAULT_TF), candles: [], overlays: Object.fromEntries(CHART_OVERLAYS.map(o => [o.id, o.on])), cpr: null };
  let unsub = null, loadSeq = 0, onData = null;
  let legendEl = null, idxByTime = new Map();
  let autoMarks = [];            // [{ts, call}] where the auto-trader placed an order for this symbol
  let paper = [], tradeLayer = null;      // the paper trades (auto and manual) to mark: entry, exit and the stop / target lines (trade-marks.js)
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
    drawing = attachDrawing(main, candleS, el);
    main.subscribeCrosshairMove(param => {
      const i = param && param.time != null ? idxByTime.get(param.time) : undefined;
      updateLegend(i ?? cur().length - 1);
    });
    main.subscribeClick(param => {
      if (!replay.on || param.time == null || drawing.active) return;
      const i = state.candles.findIndex(c => t(c) === param.time);
      if (i >= 30) { playReplay(false); setReplayIdx(i); }
    });
    new ResizeObserver(resize).observe(el);
    window.addEventListener('resize', resize);
    setInterval(refreshPaper, 15000);
    setInterval(refreshLive, 60000);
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
    tradeLayer = createTradeLayer(main);
    dayLines = createLevelLines(candleS);
    zoneLayer = createZoneLayer(main, candleS);
    tradeBox = createTradeBox(main, candleS);
    main.priceScale('vol').applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });
    const step = (color, width = 1, style = 0) => main.addLineSeries({ color, lineWidth: width, lineStyle: style, lineType: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
    lv = {
      top: step('rgba(167,139,250,.95)', 2), bottom: step('rgba(167,139,250,.95)', 2),
      pdh: step('rgba(74,222,128,.9)', 1), pdl: step('rgba(248,113,113,.9)', 1),
      vwap: main.addLineSeries({ color: '#ff8a3d', lineWidth: 2, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false }),
      ema9: main.addLineSeries({ color: '#38bdf8', lineWidth: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false }),
      ema21: main.addLineSeries({ color: '#e879f9', lineWidth: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false }),
      vwmaFast: main.addLineSeries({ color: '#2962ff', lineWidth: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false }),
      vwmaSlow: main.addLineSeries({ color: '#f23645', lineWidth: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false }),
      ceLong: main.addLineSeries({ color: '#26a69a', lineWidth: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false }),
      ceShort: main.addLineSeries({ color: '#ef5350', lineWidth: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false }),
      target: main.addLineSeries({ color: 'rgba(61,220,151,.9)', lineWidth: 1, lineStyle: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false }),
      stop: main.addLineSeries({ color: 'rgba(239,83,80,.9)', lineWidth: 1, lineStyle: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false }),
    };
  }

  const dayOf = c => istParts(c.ts).day;
  /** The CPR sweep levels and trades for the chart's symbol (5-minute rules, whatever timeframe is shown). */
  async function loadCpr(sym, seq, quiet = false) {
    if (!quiet) state.cpr = null;                      // quiet: the marks stay on the chart until the new ones arrive
    if (!state.tf.intraday) return;
    const days = state.tf.interval === '1m' ? 5 : state.tf.interval === '5m' ? 10 : 30;
    try {
      const r = await fetch(`${CONFIG.PROXY_BASE || ''}/api/cpr/history?symbol=${encodeURIComponent(sym)}&days=${days}${strategyQuery(CHART_MINUTES[state.tf.key])}`, { cache: 'no-store' });
      if (!r.ok || seq !== loadSeq) return;
      const d = await r.json();
      if (seq !== loadSeq) return;                     // another symbol was picked while the answer was being read
      state.cpr = { byDay: new Map(d.days.map(x => [x.day, x])), trades: d.trades, strategy: d.strategy || null, today: d.today || null, kinds: d.kinds || [], zones: d.zones || [], vwma: d.vwma || null, bands: d.bands || null, otherTf: d.other_tf || null };
      if (main && seq === loadSeq) {
        render();
        const seen = main.timeScale().getVisibleLogicalRange();
        if (!quiet && !replay.on && tradeBox.shown && seen && seen.to >= cur().length) fit();      // still at the latest candle: make room for the tags
      }
    } catch { /* no levels: the candles still show */ }
  }

  function drawCpr(cs) {
    const o = state.overlays, map = state.cpr?.byDay;
    const fill = (key, on) => lv[key].setData(on && map ? cs.map(c => { const L = map.get(dayOf(c))?.levels; return L && Number.isFinite(L[key]) ? { time: t(c), value: L[key] } : { time: t(c) }; }) : []);
    fill('top', o.cpr); fill('bottom', o.cpr); fill('pdh', o.levels); fill('pdl', o.levels);
    // one day's pivots only: today's, or in bar replay the day being replayed
    const day = !state.cpr ? null : replay.on && cs.length ? levelsOfDay(map.get(dayOf(cs[cs.length - 1]))?.levels) : state.cpr.today;
    dayLines.draw(day, { pivot: o.pivots, levels: o.pivots });
    zoneLayer.set(o.trades && state.tf.intraday ? zoneBoxes(state.cpr?.zones, cs) : []);
    if (o.vwap && state.tf.intraday && cs.length) { const v = vwapIst(cs); lv.vwap.setData(cs.map((c, i) => (Number.isFinite(v[i]) ? { time: t(c), value: v[i] } : { time: t(c) }))); }
    else lv.vwap.setData([]);
    // the EMA 9 / 21: with the EMA strategy shown, or switched on
    const ema = cs.length && (o.ema || state.cpr?.kinds.includes('ema')) ? emaLines(cs) : null;
    lv.ema9.setData(ema ? cs.map((c, i) => ({ time: t(c), value: ema.fast[i] })) : []);
    lv.ema21.setData(ema ? cs.map((c, i) => ({ time: t(c), value: ema.slow[i] })) : []);
    // the EMA 9 / VWMA 20 strategy's own lines
    const vwma = state.cpr && cs.length ? vwmaOnCandles(state.cpr.vwma, cs) : [];
    lv.vwmaFast.setData(vwma.map(p => ({ time: p.time, value: p.fast })));
    lv.vwmaSlow.setData(vwma.map(p => ({ time: p.time, value: p.slow })));
    // S8: the two Chandelier bands, on the timeframe the strategy runs on
    const bands = state.cpr && cs.length ? vwmaOnCandles(state.cpr.bands, cs) : [];
    lv.ceLong.setData(bands.map(p => ({ time: p.time, value: p.fast })));
    lv.ceShort.setData(bands.map(p => ({ time: p.time, value: p.slow })));
    const boxed = o.trades && state.tf.intraday ? pickTrade(state.cpr?.trades, cs) : null;
    tradeBox.set(boxed, cs);
    // every other trade's stop and target, from entry to exit (gaps between trades)
    for (const key of ['stop', 'target']) {
    const pts = [];
    if (o.trades && state.cpr) {
      let until = -1;                                  // several strategies overlap: one line can show one trade at a time, the earliest
      for (const tr of state.cpr.trades.filter(x => x !== boxed).sort((x, y) => x.entry_t - y.entry_t)) {
        const a = at(cs, (tr.at_close ? tr.signal_t : tr.entry_t) * 1000), b = at(cs, tr.exit_t * 1000);
        if (a < 0 || b < 0) continue;
        if (!Number.isFinite(tr[key]) || a <= until) continue;
        until = b;
        // the library joins points across a gap, so the last point's own segment (to the next trade) is made invisible
        for (let k = a; k <= b; k++) pts.push({ time: t(cs[k]), value: tr[key], ...(k === b ? { color: 'transparent' } : {}) });
        if (b + 1 < cs.length) pts.push({ time: t(cs[b + 1]) });
      }
    }
    const seen = new Set();
    lv[key].setData(pts.filter(p => (seen.has(p.time) ? false : seen.add(p.time))).sort((x, y) => x.time - y.time));
    }
  }

  /** Index of the last candle starting at or before ts (ms), or -1. */
  function at(cs, ts) {
    let lo = 0, hi = cs.length - 1, r = -1;
    while (lo <= hi) { const mid = (lo + hi) >> 1; if (cs[mid].ts <= ts) { r = mid; lo = mid + 1; } else hi = mid - 1; }
    return r >= 0 && ts - cs[r].ts < 24 * 3600e3 ? r : -1;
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
    drawCpr(cs);
    drawMarkers();
    updateLegend(cs.length - 1);
  }

  /** Remove everything drawn for the previous symbol, so nothing stale can stretch the price scale. */
  function clearAll() {
    candleS.setData([]); volS.setData([]);
    for (const k of Object.keys(lv)) lv[k].setData([]);
    tradeLayer.clear();
    dayLines.clear();
    zoneLayer.clear();
    tradeBox.clear();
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
    const L = state.cpr?.byDay.get(dayOf(c))?.levels;
    if (L && state.overlays.cpr) h += `<span class="lg-e50">CPR ${n2(L.bottom)}–${n2(L.top)}</span><span class="lg-e9">P ${n2(L.pivot)}</span>`;
    if (state.overlays.vwap && state.tf.intraday) { const vw = vwapIst(cs.slice(0, i + 1))[i]; if (Number.isFinite(vw)) h += `<span class="lg-vw">VWAP ${n2(vw)}</span>`; }
    const x = state.cpr?.otherTf;
    if (x && state.overlays.trades && !chosen().startsWith('builtin:')) h += `<span class="lg-e50">S8 on ${+x.shown}m candles; its alerts and paper trades use the saved ${x.saved.map(Number).join(', ')}m</span>`;
    legendEl.innerHTML = h;
  }

  /** Show the most recent bars, with the price axis auto-fitted to them (a manual price-scale drag turns autoscale off). */
  function fit() {
    const n = cur().length;
    if (!main || !n) return;
    resize();
    const bars = Math.max(45, Math.min(state.tf.intraday ? 150 : 180, Math.round(el.clientWidth / 6)));     // fewer on a narrow screen, so the candles stay readable
    main.timeScale().setVisibleLogicalRange({ from: Math.max(0, n - bars), to: n + (tradeBox.shown ? roomFor(main.timeScale().width(), Math.min(n, bars)) : 6) });
    main.priceScale('right').applyOptions({ autoScale: true });
  }

  /** Switching symbol: drop the old chart at once instead of leaving it up while the new data downloads. */
  function reset(sym) {
    if (!main) return;
    stopReplay(false);
    state.sym = sym; state.candles = []; state.loading = true;
    state.cpr = null;                                // the old symbol's levels and trade lines would stretch the new price axis
    drawing.setSymbol(sym);
    clearAll();
    if (unsub) { unsub(); unsub = null; }
  }

  /** The auto-trader's orders (each pinned to the last candle that started at or before its signal candle) and the CPR sweep trades. */
  function drawMarkers() {
    const cs = cur(), marks = [];
    if (state.overlays.trades && state.cpr) {
      const last = cs.length ? cs[cs.length - 1].ts : 0;
      marks.push(...signalMarks(state.cpr.trades, cs));
      if (state.tf.intraday) marks.push(...sweepMarks(state.cpr.zones, cs));
      for (const tr of state.cpr.trades) {
        const ce = tr.dir > 0;
        if (tr.exit_t * 1000 > last || (tr.plan && tr.why === 'end of data')) continue;      // in replay: the exit has not happened yet; S8's open trade: nor has its own
        const b = at(cs, tr.exit_t * 1000);
        if (b >= 0) marks.push({ time: t(cs[b]), position: ce ? 'aboveBar' : 'belowBar', shape: 'square', color: tr.points >= 0 ? '#3ddc97' : '#ff6b6b',
          text: `${tr.why === 'Target' ? 'TP' : /^(SL|Trail)/.test(tr.why) ? 'SL' : 'exit'} ${tr.points >= 0 ? '+' : ''}${tr.points.toFixed(1)}`, size: 1 });
      }
    }
    for (const m of autoMarks) {
      let lo = 0, hi = cs.length - 1, at = -1;
      while (lo <= hi) { const mid = (lo + hi) >> 1; if (cs[mid].ts <= m.ts) { at = mid; lo = mid + 1; } else hi = mid - 1; }
      if (at < 0 || m.ts - cs[at].ts > 24 * 3600e3) continue;
      const ce = m.call === 'BUY CE';
      marks.push({ time: t(cs[at]), position: ce ? 'belowBar' : 'aboveBar', shape: 'square', color: '#f5c542', text: 'AUTO ' + (ce ? 'CE' : 'PE'), size: 2 });
    }
    const mine = state.overlays.trades ? tradeMarks(paper, state.sym, cs) : { markers: [], segments: [] };
    tradeLayer.draw(mine.segments);
    marks.push(...mine.markers);
    marks.sort((a, b) => a.time - b.time);
    // the indicators' own crossings (EMA 9/21, VWAP, CPR) for any symbol: their own budget, so they never push the trade marks off the chart
    let ind = [];
    if (state.overlays.ind && cs.length > 1) {
      const ema = emaLines(cs), map = state.cpr?.byDay;
      ind = indicatorMarks(cs, { fast: ema.fast, slow: ema.slow, vwap: state.tf.intraday ? vwapIst(cs) : null,
        cpr: state.tf.intraday && map ? c => map.get(dayOf(c))?.levels : null, day: dayOf }).slice(-80);
    }
    candleS.setMarkers([...marks.slice(-160), ...ind].sort((a, b) => a.time - b.time));
  }

  /** The day goes on while the chart is open: every minute read the candles again, and when a new one has formed the strategy signals too (a signal comes with a closed candle). */
  async function refreshLive() {
    if (!main || document.hidden || replay.on || state.loading || !state.sym || !state.tf.intraday || !state.candles.length) return;
    const seq = loadSeq, sym = state.sym;
    const j = await yahooFetch(_toYahooSym(sym), state.tf.interval, state.tf.range);
    if (!j || seq !== loadSeq || sym !== state.sym || replay.on) return;
    const fresh = state.tf.every ? resample(toCandles(j), state.tf.every) : toCandles(j);
    if (!fresh.length) return;
    const grew = fresh[fresh.length - 1].ts !== state.candles[state.candles.length - 1].ts;
    state.candles = fresh;
    render();
    if (onData) onData(state.candles, state.tf, state.sym);
    if (grew) loadCpr(sym, seq, true);
  }

  /** Read the paper trades again (every 15 s and on each load) and redraw their marks. */
  async function refreshPaper() {
    if (!main || document.hidden) return;
    paper = await paperTrades();
    if (state.candles.length) drawMarkers();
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
    state.candles = state.tf.every ? resample(toCandles(j), state.tf.every) : toCandles(j);
    render();
    fit();
    loadCpr(sym, seq);
    refreshPaper();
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

  /** The strategy picker changed: read its signals again. */
  function reloadStrategy() { if (main && state.sym && state.candles.length) loadCpr(state.sym, loadSeq).then(() => render()); }

  function setOverlay(id, on) { state.overlays[id] = on; render(); }
  function applyTheme() {
    if (!main) return;
    main.applyOptions(chartOptions(el.clientHeight));
    const up = css('--up', '#26a69a'), down = css('--down', '#ef5350');
    candleS.applyOptions({ upColor: up, downColor: down, borderUpColor: up, borderDownColor: down, wickUpColor: up, wickDownColor: down });
    render();
  }

  return {
    init, load, reset, fit, reloadStrategy, refresh: () => { if (main) render(); }, setOverlay, setAutoMarks, applyTheme, resize,
    startReplay, stopReplay, setReplayIdx, stepReplay, playReplay, setReplaySpeed,
    onReplay(cb) { replay.cb = cb; },
    visible: cur,
    get replaying() { return replay.on; },
    get state() { return state; }, get ready() { return !!main; },
  };
})();
