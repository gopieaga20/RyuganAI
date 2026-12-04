'use strict';
/* Candlestick chart with timeframe buttons and strategy/indicator overlays (lightweight-charts v4). */
import { yahooFetch, _toYahooSym } from './market-data.js';
import { subscribeLivePrices } from './ws-prices.js';
import { Indicators } from './indicators.js';
import { buildStructure } from './smc-structure.js';
import { evaluate } from './strategies.js';
import { getDisabled, getCallRule } from './strategy-prefs.js';
import { sessionLevels } from './sr.js';
import { lastSwings } from './setup.js';
import { buildSmc } from './smc.js';
import { toCandles, vwapIst } from './candles.js';
import { CHART_TF } from './timeframes.js';

const IST_SHIFT = 19800;   // lightweight-charts draws UTC; shift so the axis reads IST

// The first group draws the parts of the strategy setup (setup.js / strategies.js) and is on by default; the rest are extra indicators and the
// older SMC drawings (they no longer vote), off by default.
export const CHART_OVERLAYS = [
  { id: 'ema9',    label: 'EMA 9',       on: true },
  { id: 'vwap',    label: 'VWAP',        on: true },
  { id: 'rsi',     label: 'RSI',         on: true },
  { id: 'sr',      label: 'Prev day OHLC + pivot', on: true },
  { id: 'swing',   label: 'Swing S/R',   on: true },
  { id: 'trend',   label: 'Trend lines', on: true },
  { id: 'pattern', label: 'Patterns',    on: true },
  { id: 'signals', label: 'Signals',     on: true },
  { id: 'vol',     label: 'Volume',      on: true },
  { id: 'ema',     label: 'EMA 21/50',   on: false },
  { id: 'bb',      label: 'Bollinger',   on: false },
  { id: 'struct',  label: 'SMC structure', on: false },
  { id: 'fvg',     label: 'FVG zones',   on: false },
  { id: 'ob',      label: 'Order blocks', on: false },
  { id: 'eq',      label: 'Equal highs/lows', on: false },
  { id: 'pd',      label: 'Premium / discount', on: false },
];

const css = (name, fallback) => getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback;

export const ChartView = (() => {
  let main = null, rsiChart = null, el = null, rsiEl = null;
  let candleS = null, volS = null, rsiS = null, rsiHi = null, rsiLo = null;
  let lines = {};                 // id -> line series (ema9, ema21, ema50, vwap, bbU, bbM, bbL)
  let fvgLines = [], priceLines = [], obLines = [], trendLines = [];
  let state = { sym: null, tf: CHART_TF[2], candles: [], overlays: Object.fromEntries(CHART_OVERLAYS.map(o => [o.id, o.on])), levels: null };
  let unsub = null, loadSeq = 0, onData = null, syncing = false;
  let legendEl = null, idxByTime = new Map(), ind = null;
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

  function init(chartEl, rsiElement, dataCb) {
    if (!window.LightweightCharts) { chartEl.innerHTML = '<div class="empty-cell">Chart library failed to load (check your internet connection).</div>'; return false; }
    el = chartEl; rsiEl = rsiElement; onData = dataCb || null;
    main = LightweightCharts.createChart(el, { ...chartOptions(el.clientHeight || 420), width: el.clientWidth });
    rsiChart = LightweightCharts.createChart(rsiEl, { ...chartOptions(rsiEl.clientHeight || 110), width: rsiEl.clientWidth });
    rsiChart.applyOptions({ rightPriceScale: { scaleMargins: { top: 0.1, bottom: 0.1 } } });
    buildSeries();
    el.style.position = 'relative';
    legendEl = document.createElement('div');
    legendEl.className = 'ch-legend';
    el.appendChild(legendEl);
    main.subscribeCrosshairMove(param => {
      const i = param && param.time != null ? idxByTime.get(param.time) : undefined;
      updateLegend(i ?? cur().length - 1);
    });
    // keep the two time axes together
    main.timeScale().subscribeVisibleLogicalRangeChange(r => { if (r && !syncing) { syncing = true; rsiChart.timeScale().setVisibleLogicalRange(r); syncing = false; } });
    rsiChart.timeScale().subscribeVisibleLogicalRangeChange(r => { if (r && !syncing) { syncing = true; main.timeScale().setVisibleLogicalRange(r); syncing = false; } });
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
    rsiChart.applyOptions({ width: rsiEl.clientWidth, height: rsiEl.clientHeight });
  }

  function buildSeries() {
    const up = css('--up', '#26a69a'), down = css('--down', '#ef5350');
    candleS = main.addCandlestickSeries({ upColor: up, downColor: down, borderUpColor: up, borderDownColor: down, wickUpColor: up, wickDownColor: down });
    volS = main.addHistogramSeries({ priceFormat: { type: 'volume' }, priceScaleId: 'vol' });
    main.priceScale('vol').applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });
    const ln = (color, width = 1, style = 0) => main.addLineSeries({ color, lineWidth: width, lineStyle: style, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
    lines = {
      ema9: ln('#f5c542', 1), ema21: ln('#4aa3ff', 1), ema50: ln('#c58bff', 2), vwap: ln('#ff8a3d', 2),
      bbU: ln('rgba(150,170,190,.7)', 1, 2), bbM: ln('rgba(150,170,190,.4)', 1, 2), bbL: ln('rgba(150,170,190,.7)', 1, 2),
    };
    rsiS = rsiChart.addLineSeries({ color: css('--accent', '#2fc66a'), lineWidth: 1, priceLineVisible: false });
    rsiHi = rsiS.createPriceLine({ price: 70, color: 'rgba(239,83,80,.6)', lineWidth: 1, lineStyle: 2, axisLabelVisible: false });
    rsiLo = rsiS.createPriceLine({ price: 30, color: 'rgba(38,166,154,.6)', lineWidth: 1, lineStyle: 2, axisLabelVisible: false });
  }

  const t = c => c.ts / 1000 + IST_SHIFT;
  const series = (candles, vals, from = 0) => candles.map((c, i) => (i >= from && Number.isFinite(vals[i]) ? { time: t(c), value: vals[i] } : null)).filter(Boolean);

  function render() {
    const cs = cur(), o = state.overlays;
    if (!cs.length) { clearAll(); return; }
    candleS.setData(cs.map(c => ({ time: t(c), open: c.o, high: c.h, low: c.l, close: c.c })));
    const upC = css('--up-soft', 'rgba(38,166,154,.45)'), dnC = css('--down-soft', 'rgba(239,83,80,.45)');
    volS.setData(o.vol ? cs.map(c => ({ time: t(c), value: c.v || 0, color: c.c >= c.o ? upC : dnC })) : []);
    const closes = cs.map(c => c.c);
    const intraday = state.tf.intraday;
    lines.ema9.setData(o.ema9 ? series(cs, Indicators.ema(closes, 9), 9) : []);
    lines.ema21.setData(o.ema ? series(cs, Indicators.ema(closes, 21), 21) : []);
    lines.ema50.setData(o.ema ? series(cs, Indicators.ema(closes, 50), 50) : []);
    lines.vwap.setData(o.vwap && intraday ? series(cs, vwapIst(cs), 1) : []);
    const bb = Indicators.bb(closes, 20, 2);
    lines.bbU.setData(o.bb ? series(cs, bb.map(b => b.upper), 20) : []);
    lines.bbM.setData(o.bb ? series(cs, bb.map(b => b.mid), 20) : []);
    lines.bbL.setData(o.bb ? series(cs, bb.map(b => b.lower), 20) : []);
    const rsiVals = Indicators.rsi(closes, 14);
    idxByTime = new Map(cs.map((c, i) => [t(c), i]));
    ind = { ema9: Indicators.ema(closes, 9), ema21: Indicators.ema(closes, 21), ema50: Indicators.ema(closes, 50), vwap: intraday ? vwapIst(cs) : null, rsi: rsiVals };
    rsiS.setData(cs.map((c, i) => (i >= 15 && Number.isFinite(rsiVals[i]) ? { time: t(c), value: rsiVals[i] } : { time: t(c) })));
    rsiEl.style.display = o.rsi ? '' : 'none';
    main.applyOptions({ height: el.clientHeight });
    if (o.rsi) rsiChart.applyOptions({ height: rsiEl.clientHeight, width: rsiEl.clientWidth });

    drawMarkers();
    drawFvg();
    drawOb();
    drawLevels();
    drawSR();
    drawTrend();
    updateLegend(cs.length - 1);
  }

  /** Remove everything drawn for the previous symbol, so nothing stale can stretch the price scale. */
  function clearAll() {
    candleS.setData([]); volS.setData([]); rsiS.setData([]);
    for (const k of Object.keys(lines)) lines[k].setData([]);
    candleS.setMarkers([]);
    for (const x of fvgLines) main.removeSeries(x);
    fvgLines = [];
    for (const x of obLines) main.removeSeries(x);
    obLines = [];
    for (const pl of priceLines) candleS.removePriceLine(pl);
    priceLines = [];
    for (const x of trendLines) main.removeSeries(x);
    trendLines = [];
    for (const pl of srLines) candleS.removePriceLine(pl);
    srLines = [];
    idxByTime = new Map(); ind = null;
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
    if (ind && state.overlays.ema9) h += `<span class="lg-e9">EMA9 ${n2(ind.ema9[i])}</span>`;
    if (ind && state.overlays.ema) h += `<span class="lg-e21">EMA21 ${n2(ind.ema21[i])}</span><span class="lg-e50">EMA50 ${n2(ind.ema50[i])}</span>`;
    if (ind && ind.vwap && state.overlays.vwap) h += `<span class="lg-vw">VWAP ${n2(ind.vwap[i])}</span>`;
    if (ind && state.overlays.rsi) h += `<span class="lg-rs">RSI ${n2(ind.rsi[i], 1)}</span>`;
    legendEl.innerHTML = h;
  }

  /** Show the most recent bars, with the price axis auto-fitted to them (a manual price-scale drag turns autoscale off). */
  function fit() {
    const n = cur().length;
    if (!main || !n) return;
    const bars = state.tf.intraday ? 150 : 180;
    main.timeScale().setVisibleLogicalRange({ from: Math.max(0, n - bars), to: n + 6 });
    main.priceScale('right').applyOptions({ autoScale: true });
    rsiChart.priceScale('right').applyOptions({ autoScale: true });
  }

  /** Switching symbol: drop the old chart at once instead of leaving it up while the new data downloads. */
  function reset(sym) {
    if (!main) return;
    stopReplay(false);
    state.sym = sym; state.candles = []; state.levels = null; state.loading = true;
    clearAll();
    if (unsub) { unsub(); unsub = null; }
  }

  function drawMarkers() {
    const cs = cur(), o = state.overlays, marks = [];
    if ((o.struct || o.eq) && cs.length > 60) {
      const R = smcOf(cs);
      if (o.struct) {                                    // BOS / CHoCH from the LuxAlgo port: swing breaks big and labelled, internal breaks small
        for (const ev of R.events) {
          const long = ev.dir === 'LONG', choch = ev.type === 'CHoCH';
          marks.push({ time: t(cs[ev.i]), position: long ? 'belowBar' : 'aboveBar', shape: long ? 'arrowUp' : 'arrowDown',
            color: choch ? (ev.internal ? '#c99a3a' : '#ffb020') : (long ? (ev.internal ? '#1f8f86' : '#26a69a') : (ev.internal ? '#b24543' : '#ef5350')),
            text: ev.internal ? (choch ? 'ch' : 'bos') : ev.type, size: ev.internal ? 1 : 2 });
        }
      }
      if (o.eq) {
        for (const q of R.eqs) marks.push({ time: t(cs[q.i]), position: q.type === 'EQH' ? 'aboveBar' : 'belowBar', shape: 'circle', color: '#a78bfa', text: q.type });
      }
    }
    if ((o.signals || o.pattern) && cs.length > 80) {
      // replay the vote over the most recent bars (no PCR: there is no history of it): mark where a CE/PE call first appears, and every completed pattern
      let prev = 'WAIT';
      for (let k = Math.max(60, cs.length - 90); k < cs.length; k++) {
        const r = evaluate(cs.slice(0, k + 1), { intraday: state.tf.intraday, disable: getDisabled(), callRule: getCallRule() });
        if (o.signals && r.ok && r.call !== 'WAIT' && prev !== r.call) {
          const ce = r.call === 'BUY CE';
          marks.push({ time: t(cs[k]), position: ce ? 'belowBar' : 'aboveBar', shape: ce ? 'arrowUp' : 'arrowDown', color: ce ? '#3ddc97' : '#ff6b6b', text: r.call, size: 2 });
        }
        if (o.pattern && r.ok && r.pattern?.vote) {
          const bull = r.pattern.vote > 0;
          marks.push({ time: t(cs[k]), position: bull ? 'belowBar' : 'aboveBar', shape: 'circle', color: bull ? '#7dd3fc' : '#f0abfc', text: patternTag(r.pattern.kind), size: 1 });
        }
        prev = r.ok ? r.call : 'WAIT';
      }
    }
    if (cs.length) {
      // auto-trader orders: pin each to the last candle that started at or before the signal candle
      for (const m of autoMarks) {
        let lo = 0, hi = cs.length - 1, at = -1;
        while (lo <= hi) { const mid = (lo + hi) >> 1; if (cs[mid].ts <= m.ts) { at = mid; lo = mid + 1; } else hi = mid - 1; }
        if (at < 0 || m.ts - cs[at].ts > 24 * 3600e3) continue;
        const ce = m.call === 'BUY CE';
        marks.push({ time: t(cs[at]), position: ce ? 'belowBar' : 'aboveBar', shape: 'square', color: '#f5c542', text: 'AUTO ' + (ce ? 'CE' : 'PE'), size: 2 });
      }
    }
    marks.sort((a, b) => a.time - b.time);
    candleS.setMarkers(marks.slice(-160));
  }

  function drawFvg() {
    for (const s of fvgLines) main.removeSeries(s);
    fvgLines = [];
    const cs = cur();
    if (!state.overlays.fvg || cs.length < 20) return;
    const S = buildStructure(cs, 3), last = cs.length - 1;
    const live = [];
    for (let q = S.fvgs.length - 1; q >= 0 && live.length < 4; q--) {
      const z = S.fvgs[q]; let dead = false;
      for (let m = z.i + 1; m <= last; m++) if (z.dir === 'LONG' ? cs[m].c < z.bottom : cs[m].c > z.top) { dead = true; break; }
      if (!dead && last - z.i < 120) live.push(z);
    }
    for (const z of live) {
      const col = z.dir === 'LONG' ? 'rgba(38,166,154,.8)' : 'rgba(239,83,80,.8)';
      for (const p of [z.top, z.bottom]) {
        const s = main.addLineSeries({ color: col, lineWidth: 1, lineStyle: 2, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
        s.setData([{ time: t(cs[z.i]), value: p }, { time: t(cs[last]), value: p }]);
        fvgLines.push(s);
      }
    }
  }

  /** The indicator's cached result for the candles on screen (rebuilt only when the data changes). */
  let smcMemo = { key: '', res: null };
  function smcOf(cs) {
    const key = `${state.sym}|${state.tf.key}|${cs.length}|${cs.length ? cs[cs.length - 1].ts : 0}`;
    if (smcMemo.key !== key) smcMemo = { key, res: buildSmc(cs) };
    return smcMemo.res;
  }

  /** Unmitigated order blocks from the LuxAlgo port, as two lines each from the block's bar to now: the 5 newest internal blocks (thin) and the 5 newest swing blocks (thick).
   *  Sky blue = bullish, orange = bearish. */
  function drawOb() {
    for (const x of obLines) main.removeSeries(x);
    obLines = [];
    const cs = cur();
    if (!state.overlays.ob || cs.length < 60) return;
    const R = smcOf(cs), last = cs.length - 1;
    // only blocks inside the price range of the bars on screen: an old block far away would stretch the price scale and squash the candles
    const win = cs.slice(-(state.tf.intraday ? 150 : 180));
    const lo = Math.min(...win.map(c => c.l)), hi = Math.max(...win.map(c => c.h));
    const live = kind => R.obs.filter(b => b.internal === kind && b.mitigatedAt === null && b.top >= lo && b.bottom <= hi).slice(-5);
    for (const ob of [...live(true), ...live(false)]) {
      const col = ob.bias > 0 ? '#38bdf8' : '#fb923c';
      for (const price of [ob.top, ob.bottom]) {
        const ln = main.addLineSeries({ color: col, lineWidth: ob.internal ? 1 : 3, lineStyle: 0, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
        ln.setData([{ time: t(cs[ob.idx]), value: price }, { time: t(cs[last]), value: price }]);
        obLines.push(ln);
      }
    }
  }

  /** Short marker text for a pattern kind. */
  function patternTag(kind) {
    const k = String(kind || '');
    return k.includes('double bottom') ? 'DB' : k.includes('double top') ? 'DT' : k.includes('triangle') ? (k.includes('ascending') ? 'Asc tri' : 'Desc tri')
      : k.includes('flag') ? (k.includes('bull') ? 'Bull flag' : 'Bear flag') : k.includes('engulfing') ? 'Engulf' : k.includes('hammer') ? 'Hammer' : k.includes('star') ? 'Star' : 'Pattern';
  }

  /** The levels the S/R and previous-day OHLC parts read (intraday charts only): previous day high / low / close, its pivot with R1 / S1, and the last
   *  two swing highs (resistance) and lows (support). */
  let srLines = [];
  function drawSR() {
    for (const pl of srLines) candleS.removePriceLine(pl);
    srLines = [];
    const cs = cur(), o = state.overlays;
    if (!state.tf.intraday || cs.length < 30) return;
    const add = (price, color, title, style = 0) => srLines.push(candleS.createPriceLine({ price, color, lineWidth: 1, lineStyle: style, axisLabelVisible: true, title }));
    const L = sessionLevels(cs, cs.length - 1);
    if (o.sr && L) {
      const P = (L.pdh + L.pdl + L.pdc) / 3;
      add(L.pdh, css('--up', '#4ade80'), 'PDH'); add(L.pdl, css('--down', '#f87171'), 'PDL'); add(L.pdc, css('--tx-3', '#94a3b8'), 'PDC');
      add(P, '#fbbf24', 'Pivot', 1); add(2 * P - L.pdl, 'rgba(74,222,128,.6)', 'R1', 2); add(2 * P - L.pdh, 'rgba(248,113,113,.6)', 'S1', 2);
    }
    if (o.swing && cs.length > 20) {
      const { lows, highs } = lastSwings(cs, cs.length - 1);
      if (highs) for (const h of highs) add(h.price, 'rgba(239,83,80,.55)', 'Swing R', 3);
      if (lows) for (const l of lows) add(l.price, 'rgba(38,166,154,.55)', 'Swing S', 3);
    }
  }

  /** Trend lines through the last two swing lows (support) and swing highs (resistance), extended to the last candle: the trend-line part's lines. */
  function drawTrend() {
    for (const x of trendLines) main.removeSeries(x);
    trendLines = [];
    const cs = cur();
    if (!state.overlays.trend || cs.length < 30) return;
    const last = cs.length - 1, { lows, highs } = lastSwings(cs, last);
    const draw = (a, b, color) => {
      const slope = (b.price - a.price) / (b.idx - a.idx);
      const s = main.addLineSeries({ color, lineWidth: 2, lineStyle: 0, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
      s.setData([{ time: t(cs[a.idx]), value: a.price }, { time: t(cs[last]), value: a.price + slope * (last - a.idx) }]);
      trendLines.push(s);
    };
    if (lows && lows[1].price > lows[0].price) draw(lows[0], lows[1], '#26a69a');          // rising support (the line the strategy rides / watches for a break)
    if (highs && highs[1].price < highs[0].price) draw(highs[0], highs[1], '#ef5350');     // falling resistance
  }

  function drawLevels() {
    for (const pl of priceLines) candleS.removePriceLine(pl);
    priceLines = [];
    const add = (price, color, title, style = 2) => priceLines.push(candleS.createPriceLine({ price, color, lineWidth: 1, lineStyle: style, axisLabelVisible: true, title }));
    const cs = cur();
    if (state.overlays.pd && cs.length >= 60) {          // swing range of the LuxAlgo port: the strong / weak high and low and the equilibrium between them
      const R = smcOf(cs), k = cs.length - 1, top = R.trailTop[k], bot = R.trailBottom[k];
      if (Number.isFinite(top) && Number.isFinite(bot)) {
        add(top, '#ef5350', R.swingBias[k] < 0 ? 'Strong High' : 'Weak High', 0); add(bot, '#26a69a', R.swingBias[k] > 0 ? 'Strong Low' : 'Weak Low', 0);
        add((top + bot) / 2, '#94a3b8', 'Equilibrium', 1);
      }
    }
    const L = state.levels; if (!L) return;
    add(L.sl, '#ef5350', 'SL'); add(L.t1, '#26a69a', 'T1'); add(L.t2, '#26a69a', 'T2');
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
  const MIN_REPLAY = 60;                       // the strategies need ~60 candles of history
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
  function setLevels(levels) { state.levels = levels; if (main) drawLevels(); }
  function applyTheme() {
    if (!main) return;
    main.applyOptions(chartOptions(el.clientHeight)); rsiChart.applyOptions(chartOptions(rsiEl.clientHeight));
    const up = css('--up', '#26a69a'), down = css('--down', '#ef5350');
    rsiChart.applyOptions({ rightPriceScale: { scaleMargins: { top: 0.1, bottom: 0.1 } } });
    rsiS.applyOptions({ color: css('--accent', '#2fc66a') });
    candleS.applyOptions({ upColor: up, downColor: down, borderUpColor: up, borderDownColor: down, wickUpColor: up, wickDownColor: down });
    render();
  }

  return {
    init, load, reset, fit, refresh: () => { if (main) render(); }, setOverlay, setLevels, setAutoMarks, applyTheme, resize,
    startReplay, stopReplay, setReplayIdx, stepReplay, playReplay, setReplaySpeed,
    onReplay(cb) { replay.cb = cb; },
    visible: cur,
    get replaying() { return replay.on; },
    get state() { return state; }, get ready() { return !!main; },
  };
})();
