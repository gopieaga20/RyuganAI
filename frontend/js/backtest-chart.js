'use strict';
/* Backtest trade chart: one day of the last run (GET /api/cpr/backtest/day, the same candles the rules saw) with the previous session for
   context, that day's CPR / pivot / PDH / PDL and VWAP, and each trade of the day: the signal candle, the entry, the stop-loss, the target,
   the last (trailed) stop and the exit. */
import { CONFIG } from './config.js';
import { tradeDrawing } from './backtest-utils.js';
import { attachDrawing } from './draw-tools.js';
import { createZoneLayer, zoneBoxes, sweepMarks } from './zone-layer.js';

const IST_SHIFT = 19800;                   // lightweight-charts draws UTC: shift so the axis reads IST
const css = (n, f) => getComputedStyle(document.documentElement).getPropertyValue(n).trim() || f;

export const BacktestChart = (() => {
  let chart = null, el = null, candleS = null, series = [], seq = 0, drawing = null, zones = null;

  function make() {
    if (chart || !window.LightweightCharts) return !!chart;
    el = document.getElementById('cbt-chart');
    const bg = css('--chart-bg', '#0b0f14'), tx = css('--chart-text', '#9aa7b4'), gr = css('--chart-grid', 'rgba(255,255,255,.05)');
    chart = LightweightCharts.createChart(el, {
      width: el.clientWidth, height: el.clientHeight || 440,
      layout: { background: { type: 'solid', color: bg }, textColor: tx, fontFamily: 'DM Mono, monospace', fontSize: 11 },
      grid: { vertLines: { color: gr }, horzLines: { color: gr } },
      rightPriceScale: { borderColor: gr, minimumWidth: 78 }, timeScale: { borderColor: gr, timeVisible: true, secondsVisible: false },
      crosshair: { mode: 0 },
    });
    const up = css('--up', '#26a69a'), down = css('--down', '#ef5350');
    candleS = chart.addCandlestickSeries({ upColor: up, downColor: down, borderUpColor: up, borderDownColor: down, wickUpColor: up, wickDownColor: down });
    new ResizeObserver(() => chart.applyOptions({ width: el.clientWidth })).observe(el);
    drawing = attachDrawing(chart, candleS, el);
    zones = createZoneLayer(chart, candleS);
    return true;
  }

  const line = (color, width, style, title, label = true) => {
    const s = chart.addLineSeries({ color, lineWidth: width, lineStyle: style, lineType: title === 'Trendline' ? 0 : 1, priceLineVisible: false, lastValueVisible: label, title, crosshairMarkerVisible: false });
    series.push(s);
    return s;
  };
  const T = ts => ts + IST_SHIFT;

  /** Draw `trades` (all of one symbol and day) on that day's candles. Returns an error text or ''. */
  async function show(sym, day, trades) {
    if (!make()) return 'Chart library failed to load (check your internet connection).';
    const my = ++seq;
    const r = await fetch(`${CONFIG.PROXY_BASE || ''}/api/cpr/backtest/day?symbol=${encodeURIComponent(sym)}&day=${day}`, { cache: 'no-store' });
    const j = await r.json().catch(() => ({}));
    if (my !== seq) return '';
    if (!r.ok) return j.detail || `Could not load the chart (${r.status}).`;
    for (const s of series) chart.removeSeries(s);
    series = [];
    const cs = j.candles;
    candleS.setData(cs.map(c => ({ time: T(c.t), open: c.o, high: c.h, low: c.l, close: c.c })));
    drawing.setSymbol(sym);
    const today = cs.filter(c => c.t >= (j.vwap[0]?.t ?? Infinity));
    const L = j.levels;
    if (L && today.length) {
      const lvl = (key, color, width, style, title) => line(color, width, style, title).setData(today.map(c => ({ time: T(c.t), value: L[key] })));
      lvl('top', 'rgba(167,139,250,.95)', 2, 0, 'CPR top'); lvl('bottom', 'rgba(167,139,250,.95)', 2, 0, 'CPR bottom'); lvl('pivot', 'rgba(251,191,36,.9)', 1, 2, 'Pivot');
      lvl('pdh', 'rgba(74,222,128,.8)', 1, 1, 'PDH'); lvl('pdl', 'rgba(248,113,113,.8)', 1, 1, 'PDL');
    }
    line('#ff8a3d', 2, 0, 'VWAP', false).setData(j.vwap.map(x => ({ time: T(x.t), value: x.v })));
    zones.set(zoneBoxes(j.zones, cs.map(c => ({ ts: c.t * 1000 }))));
    if (j.ema) for (const [key, color, title] of [['fast', '#38bdf8', 'EMA 9'], ['slow', '#e879f9', 'EMA 21']]) {
      const s = line(color, 2, 0, title);
      s.applyOptions({ lineType: 0 });
      s.setData(j.ema.map(x => ({ time: T(x.t), value: x[key] })));
    }
    if (j.vwma) for (const [key, color, title] of [['fast', '#2962ff', 'EMA 9'], ['slow', '#f23645', 'VWMA 20']]) {
      const s = line(color, 2, 0, title);
      s.applyOptions({ lineType: 0 });
      s.setData(j.vwma.map(x => ({ time: T(x.t), value: x[key] })));
    }
    const d = tradeDrawing(trades, cs);
    for (const g of d.segments) line(g.color, 2, g.style, g.title).setData(cs.filter(c => c.t >= g.from && c.t <= g.to).map(c => ({ time: T(c.t), value: g.value })));
    for (const l of d.trendlines) line('#22d3ee', 2, 0, 'Trendline', false).setData(l.map(x => ({ time: T(x.time), value: x.value })));
    candleS.setMarkers([...d.markers.filter(m => m.time != null).map(m => ({ ...m, time: T(m.time) })), ...sweepMarks(j.zones, cs.map(c => ({ ts: c.t * 1000 })))].sort((a, b) => a.time - b.time));
    // the trading day in view, a little of the previous afternoon on the left
    const first = today.length ? Math.max(0, cs.indexOf(today[0]) - Math.round(today.length / 4)) : 0;
    chart.timeScale().setVisibleLogicalRange({ from: first, to: cs.length + 2 });
    return '';
  }

  function theme() {
    if (!chart) return;
    chart.applyOptions({ layout: { background: { type: 'solid', color: css('--chart-bg', '#0b0f14') }, textColor: css('--chart-text', '#9aa7b4') } });
  }
  return { show, theme };
})();
