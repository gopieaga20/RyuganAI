'use strict';
/* Drawing tools on a lightweight-charts price chart: trend line, ray, horizontal line, vertical line, rectangle, Fibonacci retracement and
   trend-based Fib extension. Pick a tool and click (twice for two-point shapes, three times for the extension); click a drawing to select it, drag it or its ends to move it, Delete removes it.
   Drawings are kept in this browser per symbol, so the same symbol shows them on every chart and timeframe. Drawn as a series primitive,
   so they follow every scroll and zoom. Nothing here touches orders or strategies. */
import { ONE_POINT, FIB_LEVELS, EXT_LEVELS, clicksFor, extSpan, logicalToTime, distanceTo, moved, barOf, endsOf, coordinateAt } from './draw-utils.js';

const KEY = 'ui.draw.', COLOR = '#3b82f6', PICKED = '#f59e0b', NEAR = 7;
const svg = body => `<svg viewBox="0 0 16 16" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true">${body}</svg>`;
const TOOLS = [
  ['cursor', 'Select and move', svg('<path d="M3 2l9 6-4 1-2 4z"/>')],
  ['trend', 'Trend line', svg('<path d="M3 13L13 3"/><circle cx="3" cy="13" r="1.5"/><circle cx="13" cy="3" r="1.5"/>')],
  ['ray', 'Ray (extends past the second point)', svg('<path d="M3 13L15 1"/><circle cx="3" cy="13" r="1.5"/><circle cx="9" cy="7" r="1.5"/>')],
  ['hline', 'Horizontal line', svg('<path d="M1 8h14"/><circle cx="8" cy="8" r="1.5"/>')],
  ['vline', 'Vertical line', svg('<path d="M8 1v14"/><circle cx="8" cy="8" r="1.5"/>')],
  ['rect', 'Rectangle (zone)', svg('<path d="M2 4h12v8H2z"/>')],
  ['fib', 'Fibonacci retracement (click the start of the move, then the end)', svg('<path d="M2 3h12M2 7h12M2 10h12M2 13h12"/>')],
  ['fibext', 'Trend-based Fib extension (3 clicks: start of the move, its end, then where the pullback ended)', svg('<path d="M2 11L6 3l3 6"/><path d="M9 3h5M9 9h5M7 13h7"/>')],
  ['delete', 'Delete the selected drawing (Delete key)', svg('<path d="M3 4h10M6 4V2h4v2M5 4l1 10h4l1-10"/>')],
  ['clear', 'Remove every drawing of this symbol', svg('<path d="M3 3l10 10M13 3L3 13"/>')],
];
const charts = new Set();

function read(key) {
  try { const got = JSON.parse(localStorage.getItem(KEY + key) || '[]'); return Array.isArray(got) ? got : []; } catch { return []; }
}

/** `el` holds the chart, `series` is its price series. Call setSymbol() whenever the chart shows another symbol. */
export function attachDrawing(chart, series, el) {
  let symbol = '', shapes = [], tool = 'cursor', placed = [], hover = null, picked = null, drag = null, redraw = () => {};
  const times = () => series.data().map(d => d.time);
  const save = () => {
    if (!symbol) return;
    try { if (shapes.length) localStorage.setItem(KEY + symbol, JSON.stringify(shapes)); else localStorage.removeItem(KEY + symbol); } catch { /* not remembered */ }
    for (const c of charts) if (c !== api) c.reload(symbol);           // another chart of the same symbol
  };

  /* pixels <-> time and price */
  const toXY = (pt, logical) => {
    const x = logical == null ? null : coordinateAt(logical, i => chart.timeScale().logicalToCoordinate(i));
    const y = series.priceToCoordinate(pt.price);
    return x == null || y == null ? null : { x, y };
  };
  const ends = (s, all) => {                                   // [a, b, c] of a drawing in pixels
    const [la, lb] = endsOf(all, s.a, s.b);
    return [toXY(s.a, la), s.b ? toXY(s.b, lb) : null, s.c ? toXY(s.c, barOf(all, s.c.time)) : null];
  };
  const toPoint = p => {
    const logical = chart.timeScale().coordinateToLogical(p.x), price = series.coordinateToPrice(p.y);
    return logical == null || price == null ? null : { time: logicalToTime(times(), logical), price: +price.toFixed(2) };
  };
  function hit(p) {
    const all = times();
    for (const s of [...shapes].reverse()) {
      const [a, b, c] = ends(s, all);
      if (!a || (s.b && !b) || (s.c && !c)) continue;
      const end = [['c', c], ['b', b], ['a', a]].find(([, q]) => q && Math.hypot(p.x - q.x, p.y - q.y) <= NEAR);
      if (end && !ONE_POINT.has(s.type)) return { shape: s, end: end[0] };
      if (distanceTo(s.type, p, a, b, c) <= NEAR) return { shape: s, end: null };
    }
    return null;
  }

  /* drawing */
  function paint(g, size) {
    const all = times();
    if (!all.length) return;
    const list = [...shapes];
    if (placed.length && hover) {                              // what the next click would make
      const [a, b] = placed;
      list.push(b ? { id: 'preview', type: tool, a, b, c: hover } : { id: 'preview', type: clicksFor(tool) === 3 ? 'trend' : tool, a, b: hover });
    }
    for (const s of list) {
      const [a, b, c] = ends(s, all);
      if (!a || (s.b && !b) || (s.c && !c)) continue;
      const on = s.id === picked;
      g.strokeStyle = g.fillStyle = on ? PICKED : COLOR;
      g.lineWidth = on ? 2 : 1.5;
      g.font = '11px sans-serif';
      const line = (x1, y1, x2, y2) => { g.beginPath(); g.moveTo(x1, y1); g.lineTo(x2, y2); g.stroke(); };
      if (s.type === 'hline') { line(0, a.y, size.width, a.y); g.fillText(s.a.price.toFixed(2), 6, a.y - 4); }
      else if (s.type === 'vline') line(a.x, 0, a.x, size.height);
      else if (s.type === 'trend') line(a.x, a.y, b.x, b.y);
      else if (s.type === 'ray') {
        const len = Math.hypot(b.x - a.x, b.y - a.y) || 1, far = (size.width + size.height) * 3 / len;
        line(a.x, a.y, a.x + (b.x - a.x) * far, a.y + (b.y - a.y) * far);
      } else if (s.type === 'rect') {
        g.strokeRect(a.x, a.y, b.x - a.x, b.y - a.y);
        g.globalAlpha = 0.12; g.fillRect(a.x, a.y, b.x - a.x, b.y - a.y); g.globalAlpha = 1;
      } else if (s.type === 'fibext') {
        g.setLineDash([4, 4]); line(a.x, a.y, b.x, b.y); line(b.x, b.y, c.x, c.y); g.setLineDash([]);
        const [x1, x2] = extSpan(a, b, c);
        for (const f of EXT_LEVELS) {
          const y = c.y + (b.y - a.y) * f;
          line(x1, y, x2, y);
          g.fillText(`${f}  (${(s.c.price + (s.b.price - s.a.price) * f).toFixed(2)})`, x2 + 4, y + 3);
        }
      } else for (const f of FIB_LEVELS) {
        const y = b.y + (a.y - b.y) * f;                       // 0 at the end of the move, 1 back at its start
        line(a.x, y, b.x, y);
        g.fillText(`${(f * 100).toFixed(1)}%  ${(s.b.price + (s.a.price - s.b.price) * f).toFixed(2)}`, Math.max(a.x, b.x) + 4, y + 3);
      }
      if (on) for (const q of [a, b, c]) if (q) { g.beginPath(); g.arc(s.type === 'hline' ? size.width / 2 : q.x, s.type === 'vline' ? size.height / 2 : q.y, 4, 0, Math.PI * 2); g.fill(); }
    }
  }
  const view = { renderer: () => ({ draw: target => target.useMediaCoordinateSpace(({ context, mediaSize }) => { context.save(); paint(context, mediaSize); context.restore(); }) }) };
  series.attachPrimitive({ attached: p => { redraw = p.requestUpdate; }, detached: () => { redraw = () => {}; }, paneViews: () => [view], updateAllViews: () => {} });

  /* toolbar */
  el.style.position = 'relative';
  const bar = document.createElement('div');
  bar.className = 'draw-bar';
  bar.innerHTML = `<button type="button" class="draw-open" title="Drawing tools" aria-label="Drawing tools" aria-expanded="false">${svg('<path d="M2 14l1-4 8-8 3 3-8 8z"/>')}</button>` +
    `<div class="draw-list">${TOOLS.map(([id, title, icon]) => `<button type="button" data-tool="${id}" title="${title}" aria-label="${title}">${icon}</button>`).join('')}</div>`;
  el.appendChild(bar);
  function show() {
    for (const b of bar.querySelectorAll('[data-tool]')) b.classList.toggle('on', b.dataset.tool === tool);
    el.classList.toggle('drawing', tool !== 'cursor');
    redraw();
  }
  function pick(next) { tool = next; placed = []; hover = null; if (next !== 'cursor') picked = null; show(); }
  function remove() { if (!picked) return; shapes = shapes.filter(s => s.id !== picked); picked = null; save(); redraw(); }
  bar.addEventListener('click', e => {
    const b = e.target.closest('button');
    if (!b) return;
    if (b.classList.contains('draw-open')) {
      const open = bar.classList.toggle('open');
      b.setAttribute('aria-expanded', String(open));
      if (!open) pick('cursor');
    } else if (b.dataset.tool === 'delete') remove();
    else if (b.dataset.tool === 'clear') { if (shapes.length && confirm(`Remove all drawings for ${symbol}?`)) { shapes = []; picked = null; save(); pick('cursor'); } }
    else pick(b.dataset.tool);
  });

  /* placing, selecting and dragging. The chart's own click event is not used: it swallows a second click made within half a second. */
  const local = e => { const r = el.getBoundingClientRect(); return { x: e.clientX - r.left, y: e.clientY - r.top }; };
  const inPane = p => p.x >= 0 && p.y >= 0 && p.x <= chart.timeScale().width() && p.y <= el.clientHeight - chart.timeScale().height();
  let down = null;
  function place(p) {
    if (tool === 'cursor') { picked = hit(p)?.shape.id ?? null; redraw(); return; }
    const pt = toPoint(p);
    if (!pt) return;
    if (placed.length + 1 < clicksFor(tool)) { placed.push(pt); hover = pt; redraw(); return; }
    const id = `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;
    const [a, b, c] = [...placed, pt];
    shapes.push({ id, type: tool, a, ...(b ? { b } : {}), ...(c ? { c } : {}) });
    save();
    pick('cursor');
    picked = id; redraw();
  }
  el.addEventListener('pointerdown', e => {
    down = null;
    if (e.button !== 0 || !symbol || e.target.closest('.draw-bar')) return;
    const p = local(e);
    if (!inPane(p)) return;
    down = p;
    const found = tool === 'cursor' ? hit(p) : null;
    if (!found) return;
    picked = found.shape.id;                                    // the chart's own scroll is held while a drawing moves
    drag = { shape: found.shape, end: found.end, logical: chart.timeScale().coordinateToLogical(p.x), price: series.coordinateToPrice(p.y) };
    chart.applyOptions({ handleScroll: false, handleScale: false });
    redraw();
  }, true);
  window.addEventListener('pointermove', e => {
    if (!drag && !placed.length) return;
    const p = local(e), pt = toPoint(p);
    if (!pt) return;
    if (placed.length) { hover = pt; redraw(); return; }
    const bars = chart.timeScale().coordinateToLogical(p.x) - drag.logical;
    const next = drag.end ? { ...drag.shape, [drag.end]: pt } : moved(drag.shape, times(), bars, series.coordinateToPrice(p.y) - drag.price);
    shapes = shapes.map(s => (s.id === next.id ? next : s));
    redraw();
  });
  const release = e => {
    const start = down;
    down = null;
    if (drag) {
      drag = null;
      chart.applyOptions({ handleScroll: true, handleScale: true });
      save();
    } else if (start && e.type === 'pointerup') {
      const p = local(e);
      if (Math.hypot(p.x - start.x, p.y - start.y) < 6) place(p);          // a click, not a scroll of the chart
    }
  };
  window.addEventListener('pointerup', release);
  window.addEventListener('pointercancel', release);

  const api = {
    setSymbol(next) {
      if (next === symbol) { api.reload(symbol); return; }
      symbol = next || ''; shapes = symbol ? read(symbol) : []; picked = null;
      pick('cursor');
    },
    /** True while a tool is picked, so the chart's own click actions can stand aside. */
    get active() { return tool !== 'cursor'; },
    key(e) {
      if (e.key === 'Escape' && (tool !== 'cursor' || picked)) { picked = null; pick('cursor'); return true; }
      if ((e.key === 'Delete' || e.key === 'Backspace') && picked) { remove(); return true; }
      return false;
    },
    deselect(target) { if (picked && !el.contains(target)) { picked = null; redraw(); } },
    reload(of) { if (symbol && of === symbol) { shapes = read(symbol); redraw(); } },
  };
  charts.add(api);
  show();
  return api;
}

if (typeof document !== 'undefined') {
  document.addEventListener('pointerdown', e => { for (const c of charts) c.deselect(e.target); }, true);
  document.addEventListener('keydown', e => {
    if (/INPUT|SELECT|TEXTAREA/.test(document.activeElement?.tagName || '')) return;
    for (const c of charts) if (c.key(e)) { e.preventDefault(); e.stopImmediatePropagation(); break; }
  }, true);
}
