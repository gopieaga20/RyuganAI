'use strict';

import { requireLogin } from './auth.js';          // first: installs the fetch wrapper that carries the session before any other module fetches
import { initProfile } from './profile.js';
import { initScreener, refreshScreener } from './screener.js';
import { initConfluence, refreshConfluence } from './confluence.js';
import { initBacktest } from './backtest.js';
import { isLiveAllowed, prefsLoaded } from './strategy-prefs.js';
import { DOM } from './dom-utils.js';
import { State } from './state.js';
import { WL } from './watchlist.js';
import { MOVERS_LIST } from './symbols.js';
import { CONFIG } from './config.js';
import { fetchLiveTickers, fetchGlobalCues, debounceSearch } from './market-data.js';
import { generateMorningBrief, analyzeFO, loadSectors } from './signals.js';
import { askA, sendChat } from './chat.js';
import { PAGES, parseRoute, hashFor, titleFor } from './route.js';
import { loadRisk } from './risk.js';
import { initTiles } from './tiles.js';
import { initFolds } from './fold.js';
import { initTilt } from './tilt.js';
import { loadLotSizes } from './lot-sizes.js';
import {
  refreshPaperTrading, resetPaperTrading, paperTradingLoop, _fetchDayStats,
  onPTSymSelect, ptSetDir, ptOrderTypeChange, ptLevelsChange, ptPlaceOrder, ptFetchLTP,
  executePaperTrade, squareOffPosition, ptModifyPosition, cancelPTOrder
} from './paper-trading.js';
import { openStockBrowser, closeStockBrowser } from './stock-browser.js';
import { loadOptionChain, runFoAnalysis } from './option-chain.js';
import { openChainPage, closeChainFull } from './chain-page.js';
import { initChartPage, openChartPage, onThemeChange } from './chart-page.js';
import { openIndicatorPage } from './indicator-page.js';
import { loadHome } from './home.js';
import { initAutoTrade, refreshAutoTrade } from './autotrade.js';
import { initLive, refreshAll as refreshLive } from './live.js';

/* ═══════════════════════════════════════════
   MODULE: LOADING
═══════════════════════════════════════════ */
export function showOv(msg = 'LOADING...') {
  DOM.setText('ovMsg', msg);
  document.getElementById('ov')?.classList.add('show');
}

export function hideOv() {
  document.getElementById('ov')?.classList.remove('show');
}

/* ═══════════════════════════════════════════
   MODULE: CLOCK & MARKET STATUS
═══════════════════════════════════════════ */
export function tick() {
  const ist = new Date(new Date().toLocaleString('en-US', { timeZone: 'Asia/Kolkata' }));
  const h = String(ist.getHours()).padStart(2, '0');
  const m = String(ist.getMinutes()).padStart(2, '0');
  const s = String(ist.getSeconds()).padStart(2, '0');
  DOM.setText('clock', `${h}:${m}:${s} IST`);
  const mins = ist.getHours() * 60 + ist.getMinutes();
  const open = ist.getDay() >= 1 && ist.getDay() <= 5 && mins >= 9 * 60 + 15 && mins <= 15 * 60 + 30;
  const statusEl = document.getElementById('mstatus-txt');
  const box = document.querySelector('.tb-market');
  if (box) { box.classList.toggle('open', open); box.classList.toggle('closed', !open); }      // the colours come from CSS
  if (statusEl) statusEl.textContent = open ? 'MARKET OPEN' : 'MARKET CLOSED';
}
setInterval(tick, 1000);
tick();

/* ═══════════════════════════════════════════
   MODULE: TAB NAVIGATION
═══════════════════════════════════════════ */
const ALL_TABS = PAGES;
/** Show one page. Each page has its own address (#/paper): a click adds a history entry, so Back, Forward, refresh and bookmarks work.
 *  `fromRoute` is set when the address itself changed (load, Back, Forward), so it is not written back. */
export function switchTab(t, { fromRoute = false } = {}) {
  if (!ALL_TABS.includes(t)) return;
  if (t === 'live' && prefsLoaded() && !isLiveAllowed()) { t = 'dash'; if (fromRoute) try { history.replaceState(null, '', hashFor('dash')); } catch { } }           // Profile > Live trading is off: the page is not reachable, not even by address
  if (t !== 'chart' && document.getElementById('dash-chart')?.classList.contains('full')) document.getElementById('ch-full')?.click();   // leave chart full view
  if (t !== 'chain') closeChainFull();
  try {
    if (!fromRoute && location.hash.split('?')[0] !== hashFor(t)) history.pushState(null, '', hashFor(t));
    document.title = titleFor(t);
  } catch { /* an unusual environment (file://, sandbox): navigation still works, only the address stays as it is */ }
  // Update sidebar nav active state
  document.querySelectorAll('.nav-btn').forEach(el => {
    el.classList.toggle('active', el.dataset.tab === t);
  });
  // Switch visible tab pane
  document.querySelectorAll('.tab-pane').forEach(el => el.classList.remove('active'));
  document.getElementById(`tab-${t}`)?.classList.add('active');
  window.dispatchEvent(new Event('resize'));   // charts size themselves to their pane
  // on the phone the nav is a scrolling bottom bar: keep the active page's button in view
  const nav = document.querySelector('.sb-nav'), btn = nav?.querySelector('.nav-btn.active');
  if (nav && btn && nav.scrollWidth > nav.clientWidth) nav.scrollTo({ left: btn.offsetLeft - (nav.clientWidth - btn.offsetWidth) / 2, behavior: 'auto' });
  // Refresh paper trading data when switching to that tab
  if (t === 'paper') { refreshPaperTrading(); refreshAutoTrade(); loadRisk(); }
  if (t === 'dash') loadHome();
  if (t === 'chart') openChartPage();
  if (t === 'live') refreshLive();
  if (t === 'screener') { refreshScreener(); refreshConfluence(); }
  if (t === 'backtest') initBacktest();
  if (t === 'indicator') openIndicatorPage();
  if (t === 'chain') openChainPage();
}


/* ═══════════════════════════════════════════
   INIT
═══════════════════════════════════════════ */
window.addEventListener('load', async () => {
  const user = await requireLogin();               // the login screen, until a session exists
  await initProfile(user);                         // profile menu + settings (also loads the strategy toggles and the live permission)
  // Initialize watchlist
  WL.init();
  initWatchlistPanel();
  initChartPage();
  initAutoTrade();
  initLive();
  initScreener();
  initConfluence();
  initTiles(); initTilt(); initFolds();
  // open the page named in the address (a refresh or a pasted link); an unknown or empty address means the Dashboard
  const first = parseRoute(location.hash);
  try { history.replaceState(null, '', hashFor(first) + (first === 'chart' && location.hash.includes('?') ? location.hash.slice(location.hash.indexOf('?')) : '')); } catch { }
  switchTab(first, { fromRoute: true });
  window.addEventListener('hashchange', () => switchTab(parseRoute(location.hash), { fromRoute: true }));   // Back / Forward / edited address

  // Initial data fetches
  try { await refreshPaperTrading(); await _fetchDayStats(); } catch { }
  State.pnlInterval = setInterval(paperTradingLoop, 5000);

  fetchLiveTickers();
  setInterval(fetchLiveTickers, 60000);

  fetchGlobalCues();
  setInterval(() => { if (!document.hidden) fetchGlobalCues(); }, 60000);   // used to load once and never again
  loadLotSizes();                   // current lot sizes from the exchange list, not hardcoded

  DOM.setText('nticker', 'Welcome to R-Yugan AI');
});

/* ═══════════════════════════════════════════
   Expose inline-handler targets on window.
   index.html calls these via onclick/onchange/oninput attributes
   (both static markup and runtime-generated HTML strings).
═══════════════════════════════════════════ */
window.switchTab = switchTab;

/* The watchlist panel on the right. The list of the 9:20 movers is filled from the server each time it opens. */
function initWatchlistPanel() {
  const drawer = document.getElementById('wl-drawer'), button = document.getElementById('wl-open');
  const show = open => {
    drawer.hidden = !open;
    button.setAttribute('aria-expanded', String(open));
    if (open) { WL.refresh(); loadMovers(); }
  };
  button.addEventListener('click', () => show(drawer.hidden));
  document.getElementById('wl-close').addEventListener('click', () => show(false));
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && !drawer.hidden) show(false); });
  loadMovers();
}

async function loadMovers() {
  try {
    const r = await fetch(`${CONFIG.PROXY_BASE || ''}/api/movers`, { cache: 'no-store' });
    const m = r.ok ? await r.json() : null;
    if (!m?.date) return;
    WL.setList(MOVERS_LIST, [...m.gainers, ...m.losers].map(x => x.symbol), m.date);
    document.getElementById('wl-note').textContent = `“Movers 9:20” was last filled on ${m.date} at ${m.time} IST.`;
  } catch { /* the panel works without it */ }
}

/* Theme: dark by default, light on request; the choice is remembered. */
export function toggleTheme() {
  const next = document.documentElement.getAttribute('data-theme') === 'light' ? 'dark' : 'light';
  document.documentElement.setAttribute('data-theme', next);
  try { localStorage.setItem('ryugan_theme', next); } catch { /* private mode */ }
  onThemeChange();
}
window.toggleTheme = toggleTheme;

window.fetchGlobalCues = fetchGlobalCues;
window.debounceSearch = debounceSearch;
window.generateMorningBrief = generateMorningBrief;
window.analyzeFO = analyzeFO;
window.loadSectors = loadSectors;
window.askA = askA;
window.sendChat = sendChat;
window.ptSetDir = ptSetDir;
window.ptOrderTypeChange = ptOrderTypeChange;
window.ptLevelsChange = ptLevelsChange;
window.onPTSymSelect = onPTSymSelect;
window.ptPlaceOrder = ptPlaceOrder;
window.ptFetchLTP = ptFetchLTP;
window.refreshPaperTrading = refreshPaperTrading;
window.resetPaperTrading = resetPaperTrading;
window.WL = WL;
// Not referenced by static index.html markup, but generated dynamically into
// onclick="..." attributes by renderSigCard() / renderPTPositions() at runtime
// (see paper-trading.js) — must stay on window for those clicks to work.
window.executePaperTrade = executePaperTrade;
window.squareOffPosition = squareOffPosition;
window.cancelPTOrder = cancelPTOrder;
window.ptModifyPosition = ptModifyPosition;
window.openStockBrowser = openStockBrowser;
window.closeStockBrowser = closeStockBrowser;
window.loadOptionChain = loadOptionChain;
window.runFoAnalysis = runFoAnalysis;
