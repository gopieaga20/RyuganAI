'use strict';

import { CONFIG } from './config.js';
import { DOM } from './dom-utils.js';
import { State } from './state.js';
import { getPrice, yahooFetch, fetchGlobalCues, updateVIX, _SYM_MAP } from './market-data.js';
import { Indicators } from './indicators.js';
import { NewsFilter, applyNewsSentiment, setNiftyLastNewsSym } from './news.js';
import { callClaude, extractJson } from './ai.js';
import { showOv, hideOv } from './app.js';
import { SIGNAL_TF } from './timeframes.js';
import { chainCardsActive } from './option-chain.js';

/* ═══════════════════════════════════════════
   MODULE: ALGORITHMIC ENGINE (no API key needed)
   Computes real signals from Yahoo Finance data
═══════════════════════════════════════════ */
export async function algoFallback(prompt) {
  const p = prompt.toLowerCase();

  if (p.includes('morning brief')) return await algoMorningBrief();
  if (p.includes('f&o options')) return await algoFO(prompt);
  if (p.includes('sectoral index')) return await algoSectors();
  if (p.includes('global market data')) return await algoGlobal();
  return 'Add your Anthropic API key (Settings panel) to unlock full AI analysis. Algorithmic engine is active for price data.';
}

export async function algoMorningBrief() {
  // Fetch real global cues first
  let globalCues = {};
  try {
    const base = CONFIG.PROXY_BASE || '';
    const r = await window.fetch(`${base}/api/global-cues`);
    if (r.ok) globalCues = await r.json();
  } catch (_) {}

  const [nf, bnf, vix, crude, usdinr] = await Promise.all([
    getPrice('^NSEI'), getPrice('^NSEBANK'), getPrice('^INDIAVIX'),
    getPrice('CL=F'), getPrice('INR=X')
  ]);
  const nfC = nf?.c || 23000;
  const bnfC = bnf?.c || 53000;
  const giftVal = globalCues.gift_nifty?.val ?? (nf ? nf.c.toFixed(0) : 'N/A');
  const giftPct = globalCues.gift_nifty?.pct ?? 0;
  const giftBias = giftPct >= 0 ? 'positive gap-up' : 'negative gap-down';

  return JSON.stringify({
    date: new Date().toLocaleDateString('en-IN'),
    nifty: nfC.toFixed(2), bnifty: bnfC.toFixed(2),
    vix: (vix?.c || 15).toFixed(2),
    gift_nifty: `${giftVal} (${giftPct >= 0 ? '+' : ''}${giftPct.toFixed(2)}%)`,
    global_bias: globalCues.bias ?? ((nf?.diff >= 0) ? 'POSITIVE' : 'NEGATIVE'),
    dow: globalCues.dow?.val ?? 'N/A',
    crude: globalCues.crude?.val ?? `$${(crude?.c || 78).toFixed(2)}`,
    usdinr: globalCues.usdinr?.val ?? (usdinr?.c || 83).toFixed(2),
    gold: globalCues.gold?.val ?? 'N/A',
    overall_bias: (nf?.diff >= 0 && giftPct >= 0) ? 'BULLISH' : (nf?.diff < 0 && giftPct < 0) ? 'BEARISH' : 'NEUTRAL',
    nifty_support: (nfC * 0.99).toFixed(0), nifty_resist: (nfC * 1.01).toFixed(0),
    bnf_support: (bnfC * 0.99).toFixed(0), bnf_resist: (bnfC * 1.01).toFixed(0),
    fii_buy: 'N/A', fii_sell: 'N/A', fii_net: 'N/A',
    dii_buy: 'N/A', dii_sell: 'N/A', dii_net: 'N/A',
    sgx: giftVal,
    top_sectors: ['Live sector scan active'],
    avoid: ['Check VIX levels'],
    key_news: [`GIFT Nifty: ${giftVal} ${giftBias}`, `VIX: ${(vix?.c || 15).toFixed(2)}`, `Global bias: ${globalCues.bias ?? 'N/A'}`],
    analyst_brief: `Real-time data: GIFT Nifty at ${giftVal} signals ${giftBias}. Add API key for full AI analysis.`,
    strategy: (nf?.diff >= 0) ? 'Buy on dips with tight SL near support.' : 'Sell on rallies at VWAP rejection.'
  });
}

// F&O indices with a directly usable Yahoo Finance spot ticker.
const _FO_INDEX_YAHOO = {
  NIFTY: '^NSEI', BANKNIFTY: '^NSEBANK', SENSEX: '^BSESN',
};
// Indices that exist in NSE's F&O universe but have no reliable free Yahoo
// spot ticker — flagged explicitly rather than silently approximated with
// the wrong index's price, which would be misleading in a trading tool.
const _FO_INDEX_NO_SPOT = new Set(['FINNIFTY', 'MIDCPNIFTY', 'NIFTYNXT50', 'BANKEX', 'SENSEX50', 'NIFTYFPI']);

function _resolveFOSpotSymbol(name) {
  const key = (name || '').replace(/\s+/g, '').toUpperCase();
  if (_FO_INDEX_YAHOO[key]) return _FO_INDEX_YAHOO[key];
  if (_FO_INDEX_NO_SPOT.has(key)) return null;
  if (_SYM_MAP[name?.toUpperCase()]) return _SYM_MAP[name.toUpperCase()];
  // Treat anything else as an F&O stock underlying (bare NSE symbol, e.g. "RELIANCE").
  return key + '.NS';
}

function _foStrikeStep(name, spot) {
  const key = (name || '').replace(/\s+/g, '').toUpperCase();
  const known = { NIFTY: 50, BANKNIFTY: 100, SENSEX: 100 };
  if (known[key]) return known[key];
  if (spot > 5000) return 100;
  if (spot > 2000) return 50;
  if (spot > 500) return 20;
  if (spot > 100) return 10;
  return 5;
}

export async function algoFO(prompt) {
  const m = prompt.match(/Analyze F&O options data for\s+(.+?)\s+on NSE/i);
  const rawSym = (m ? m[1] : 'NIFTY').trim();
  const ySym = _resolveFOSpotSymbol(rawSym);
  const nf = ySym ? await getPrice(ySym) : null;

  if (!nf?.c) {
    return JSON.stringify({
      pcr: 'N/A', pcr_signal: 'neutral',
      max_pain: 'N/A', max_pain_note: `Spot price unavailable for ${rawSym}.`,
      iv: 'N/A', iv_state: '', iv_strategy: 'Live IV unavailable',
      oi_interpretation: `Could not fetch a live spot price for "${rawSym}" via the free data feed. Try a major index (NIFTY, BANKNIFTY, SENSEX) or an F&O stock by its NSE symbol (e.g. RELIANCE, TCS, HDFCBANK).`,
      greeks: [], oi_levels: [],
      recommendation: `No data available for ${rawSym}.`
    });
  }

  const spot = nf.c;
  const step = _foStrikeStep(rawSym, spot);
  const atm = Math.round(spot / step) * step;
  return JSON.stringify({
    pcr: 'N/A', pcr_signal: (nf.diff >= 0) ? 'bullish' : 'bearish',
    max_pain: atm.toString(), max_pain_note: `ATM strike estimate, not true max pain — ${rawSym}`,
    // No live IV/Greeks/OI-level data here — leave them empty rather than show invented numbers.
    iv: 'N/A', iv_state: '', iv_strategy: 'Live IV unavailable',
    oi_interpretation: `Spot-based estimate for ${rawSym}. For real open interest, PCR and max pain see the Live Option Chain above.`,
    greeks: [],
    oi_levels: [],
    recommendation: (nf.diff >= 0) ? `Bullish setup, ${rawSym} spot ${spot.toFixed(2)}` : `Bearish setup, ${rawSym} spot ${spot.toFixed(2)}`
  });
}

export async function algoSectors() {
  const syms = [
    { n: 'BANKING', s: '^NSEBANK' }, { n: 'IT', s: '^CNXIT' },
    { n: 'PHARMA', s: '^CNXPHARMA' }, { n: 'AUTO', s: '^CNXAUTO' },
    { n: 'FMCG', s: '^CNXFMCG' }, { n: 'METAL', s: '^CNXMETAL' },
    { n: 'ENERGY', s: '^CNXENERGY' }
  ];
  const results = await Promise.all(syms.map(async x => {
    const d = await getPrice(x.s);
    return { name: x.n, change: d ? `${d.diff > 0 ? '+' : ''}${d.pct.toFixed(2)}%` : '0.00%', val: d?.pct || 0 };
  }));
  const sorted = [...results].sort((a, b) => b.val - a.val);
  return JSON.stringify({
    sectors: results.map(x => ({ name: x.name, change: x.change })),
    rotation_signal: 'Live sector indices from Yahoo Finance proxy.',
    top_picks: [
      { sector: sorted[0]?.name || 'N/A', stock: 'Sector Leader', reason: 'Momentum' },
      { sector: sorted[1]?.name || 'N/A', stock: 'Runner Up', reason: 'Strength' }
    ],
    avoid: [sorted[sorted.length - 1]?.name || 'N/A']
  });
}

export async function algoGlobal() {
  try {
    const base = CONFIG.PROXY_BASE || '';
    const r = await window.fetch(`${base}/api/global-cues`);
    if (r.ok) {
      const d = await r.json();
      return JSON.stringify({
        sgx:    d.gift_nifty?.val ?? 'N/A',
        gift_pct: d.gift_nifty?.pct ?? 0,
        dow:    d.dow?.val    ?? 'N/A',
        crude:  d.crude?.val  ?? 'N/A',
        usdinr: d.usdinr?.val ?? 'N/A',
        gold:   d.gold?.val   ?? 'N/A',
        dxy:    d.dxy?.val    ?? 'N/A',
        bias:   d.bias        ?? 'NEUTRAL',
        timestamp: d.timestamp
      });
    }
  } catch (_) {}
  // Fallback to Yahoo
  const [dj, crude, dxy, inr] = await Promise.all([
    getPrice('^DJI'), getPrice('CL=F'), getPrice('DX-Y.NYB'), getPrice('INR=X')
  ]);
  return JSON.stringify({
    sgx: 'N/A',
    dow: dj ? `${dj.c.toFixed(0)} (${dj.pct > 0 ? '+' : ''}${dj.pct.toFixed(2)}%)` : 'N/A',
    crude: crude ? `$${crude.c.toFixed(2)} (${crude.pct > 0 ? '+' : ''}${crude.pct.toFixed(2)}%)` : 'N/A',
    usdinr: inr ? `${inr.c.toFixed(2)}` : 'N/A',
    gold: 'MCX Live',
    dxy: dxy ? `${dxy.c.toFixed(2)} (${dxy.pct > 0 ? '+' : ''}${dxy.pct.toFixed(2)}%)` : 'N/A',
    bias: (dj?.diff >= 0) ? 'positive' : 'negative'
  });
}

/* ═══════════════════════════════════════════
   MODULE: TAB 3 — MORNING BRIEF
═══════════════════════════════════════════ */
export async function generateMorningBrief() {
  showOv('GENERATING MORNING INTELLIGENCE...');
  try {
    // Fetch real-time global cues and news in parallel first
    const base = CONFIG.PROXY_BASE || '';
    const [gcRes, newsEntry] = await Promise.all([
      window.fetch(`${base}/api/global-cues`).then(r => r.ok ? r.json() : null).catch(() => null),
      NewsFilter.fetch('NIFTY')
    ]);

    const giftVal   = gcRes?.gift_nifty?.val ?? 'N/A';
    const giftPct   = gcRes?.gift_nifty?.pct ?? 0;
    const giftDir   = giftPct >= 0 ? 'gap-up' : 'gap-down';
    const globalBias = gcRes?.bias ?? 'NEUTRAL';
    const topNews   = (newsEntry?.headlines ?? []).slice(0, 4).map(h => h.title).join('; ');
    const sentimentLabel = newsEntry?.sentiment?.label ?? 'NEUTRAL';

    const contextBlock = `
Real-time data (do NOT override these values):
- GIFT Nifty: ${giftVal} (${giftPct >= 0 ? '+' : ''}${giftPct.toFixed(2)}%) — indicating ${giftDir} for Indian markets
- Dow Jones: ${gcRes?.dow?.val ?? 'N/A'}
- WTI Crude: ${gcRes?.crude?.val ?? 'N/A'}
- USD/INR: ${gcRes?.usdinr?.val ?? 'N/A'}
- Gold: ${gcRes?.gold?.val ?? 'N/A'}
- DXY: ${gcRes?.dxy?.val ?? 'N/A'}
- Overall Global Bias: ${globalBias}
- Live News Sentiment: ${sentimentLabel}
- Top Headlines: ${topNews || 'fetch from news sources'}

Our intraday strategy framework:
• BUY signals: VWAP support + RSI > 55 + EMA 9 > EMA 21 + positive global cues
• SELL signals: VWAP rejection + RSI < 45 + EMA 9 < EMA 21 + negative global cues
• HOLD: conflicting signals, VIX > 20, high-impact news pending
• Preferred setups: 15m breakout after 9:30 AM, Bank Nifty leading
• Risk: max 1% capital per trade, 1:2 RR minimum
`;

    const prompt = `Generate a comprehensive Indian stock market morning brief for intraday traders today.
${contextBlock}
Incorporate the real-time data above into your analysis. Also search for: Nifty 50 levels, Bank Nifty levels, India VIX, FII/DII data, any major corporate news.
Respond ONLY in JSON:
{"date":"today","nifty":"level","bnifty":"level","vix":"level","overall_bias":"BULLISH/BEARISH/NEUTRAL","nifty_support":"level","nifty_resist":"level","bnf_support":"level","bnf_resist":"level","fii_buy":"cr","fii_sell":"cr","fii_net":"cr","dii_buy":"cr","dii_sell":"cr","dii_net":"cr","crude":"price","usdinr":"rate","gold":"price","sgx":"GIFT Nifty level","top_sectors":["s1","s2","s3"],"avoid":["s1"],"key_news":["n1","n2","n3","n4"],"analyst_brief":"3-4 sentence morning brief integrating global cues and news","strategy":"specific intraday strategy for today based on gap direction and our framework","premarket_note":"1 sentence on what the ${giftDir} in GIFT Nifty means for today's open"}`;

    const raw = await callClaude(prompt, CONFIG.ANALYST_PERSONA);
    const d = extractJson(raw);
    if (!d) throw new Error('parse fail');

    // Inject real GIFT Nifty value always
    if (gcRes?.gift_nifty) d.sgx = giftVal;

    const bc = d.overall_bias === 'BULLISH' ? 'var(--green)' : d.overall_bias === 'BEARISH' ? 'var(--down)' : 'var(--warn)';
    DOM.setHtml('morning-content', `
      <div class="bias-header" style="color:${bc}">${DOM.esc(d.overall_bias || 'NEUTRAL')}</div>
      <p style="font-size:13px;color:var(--text2);line-height:1.7;margin-bottom:14px;">${DOM.esc(d.analyst_brief || '')}</p>
      <div class="cue-row"><span class="cue-label">Nifty Support</span><span class="cue-val down">${DOM.esc(d.nifty_support || '--')}</span></div>
      <div class="cue-row"><span class="cue-label">Nifty Resistance</span><span class="cue-val up">${DOM.esc(d.nifty_resist || '--')}</span></div>
      <div class="cue-row"><span class="cue-label">BNF Support</span><span class="cue-val down">${DOM.esc(d.bnf_support || '--')}</span></div>
      <div class="cue-row"><span class="cue-label">BNF Resistance</span><span class="cue-val up">${DOM.esc(d.bnf_resist || '--')}</span></div>
      <div style="margin-top:12px;font-size:13px;color:var(--blue);font-style:italic;">${DOM.esc(d.strategy || '')}</div>
      <div style="margin-top:10px;display:flex;flex-wrap:wrap;gap:6px;">${(d.top_sectors || []).map(s => `<span class="tag">${DOM.esc(s)}</span>`).join('')}</div>`);

    const fn = parseFloat((d.fii_net || '0').replace(/[₹,]/g, '')) || 0;
    const dn = parseFloat((d.dii_net || '0').replace(/[₹,]/g, '')) || 0;
    DOM.setHtml('fii-table', `
      <tr>
        <td style="font-weight:700;color:var(--blue)">FII / FPI</td>
        <td class="up">${DOM.esc(d.fii_buy || '--')}</td>
        <td class="down">${DOM.esc(d.fii_sell || '--')}</td>
        <td class="${fn >= 0 ? 'up' : 'down'}">${DOM.esc(d.fii_net || '--')}</td>
        <td><div style="height:4px;background:${fn >= 0 ? 'var(--green)' : 'var(--down)'};border-radius:2px;width:60%;"></div></td>
        <td><span class="badge ${fn >= 0 ? 'badge-buy' : 'badge-sell'}">${fn >= 0 ? 'BUYING' : 'SELLING'}</span></td>
      </tr>
      <tr>
        <td style="font-weight:700;color:var(--blue)">DII</td>
        <td class="up">${DOM.esc(d.dii_buy || '--')}</td>
        <td class="down">${DOM.esc(d.dii_sell || '--')}</td>
        <td class="${dn >= 0 ? 'up' : 'down'}">${DOM.esc(d.dii_net || '--')}</td>
        <td><div style="height:4px;background:${dn >= 0 ? 'var(--green)' : 'var(--down)'};border-radius:2px;width:60%;"></div></td>
        <td><span class="badge ${dn >= 0 ? 'badge-buy' : 'badge-sell'}">${dn >= 0 ? 'BUYING' : 'SELLING'}</span></td>
      </tr>`);

    DOM.setHtml('news-area', (d.key_news || []).map(n =>
      `<div class="news-item">${DOM.esc(n)}</div>`
    ).join(''));
    DOM.setText('nticker', (d.key_news || []).join(' ⚡ '));

    if (d.crude) DOM.setText('gc-crude', d.crude);
    if (d.gold) DOM.setText('gc-gold', d.gold);
    if (d.sgx) DOM.setText('gc-sgx', d.sgx);
  } catch (e) { console.error(e); }
  hideOv();
}

/* ═══════════════════════════════════════════
   MODULE: TAB 4 — F&O
═══════════════════════════════════════════ */
export async function analyzeFO() {
  const sym = (document.getElementById('fo-sym')?.value || '').trim() || 'NIFTY';
  showOv(`F&O SCAN: ${sym}...`);
  try {
    const prompt = `Analyze F&O options data for ${sym} on NSE India.
Search for current PCR, max pain strike, implied volatility for ${sym}.
Respond ONLY in JSON:
{"pcr":"value","pcr_signal":"bullish/bearish/neutral","max_pain":"strike","max_pain_note":"brief","iv":"xx%","iv_state":"low/normal/high","iv_strategy":"brief","oi_interpretation":"2 sentence OI analysis","greeks":[{"strike":"ATM","type":"CE","delta":"0.50","gamma":"0.003","theta":"-45","vega":"120","oi_chg":"+12%"},{"strike":"ATM-100","type":"PE","delta":"-0.45","gamma":"0.003","theta":"-42","vega":"115","oi_chg":"+18%"}],"oi_levels":[{"strike":"highest CE","type":"CE","oi":"value","note":"resistance"},{"strike":"highest PE","type":"PE","oi":"value","note":"support"}],"recommendation":"specific trade"}`;

    const raw = await callClaude(prompt, CONFIG.ANALYST_PERSONA);
    const d = extractJson(raw);
    if (!d) throw new Error('parse');

    const pc = d.pcr_signal === 'bullish' ? 'var(--green)' : d.pcr_signal === 'bearish' ? 'var(--down)' : 'var(--warn)';
    // Real PCR / max pain from the live option chain take priority over this estimate.
    if (!chainCardsActive()) {
      const pcrNum = parseFloat(d.pcr);
      DOM.setText('pcr-val', d.pcr || '--');
      DOM.setColor('pcr-val', pc);
      DOM.setText('pcr-int', isNaN(pcrNum)
        ? 'Needs the live option chain (Angel One)'
        : ((d.pcr_signal || '').toUpperCase()) + ' — ' + (pcrNum > 1 ? 'Puts heavy, bullish' : 'Calls heavy, bearish'));
      DOM.setText('mp-val', d.max_pain || '--');
      DOM.setText('mp-note', d.max_pain_note || '');
    }
    DOM.setText('iv-val', d.iv || '--%');
    DOM.setText('iv-note', [(d.iv_state || '').toUpperCase(), d.iv_strategy || ''].filter(Boolean).join(' — '));

    DOM.setHtml('greeks-tbl', !(d.greeks || []).length
      ? '<tr><td colspan="7" class="empty-cell">Live Greeks unavailable (no data from the Greeks feed)</td></tr>'
      : (d.greeks || []).map(g =>
      `<tr>
        <td style="font-weight:600">${DOM.esc(g.strike)}</td>
        <td>${DOM.esc(g.type)}</td>
        <td style="color:var(--blue)">${DOM.esc(g.delta)}</td>
        <td>${DOM.esc(g.gamma)}</td>
        <td style="color:var(--down)">${DOM.esc(g.theta)}</td>
        <td style="color:var(--warn)">${DOM.esc(g.vega)}</td>
        <td class="${(g.oi_chg || '').includes('+') ? 'up' : 'down'}">${DOM.esc(g.oi_chg)}</td>
      </tr>`
    ).join(''));

    DOM.setHtml('oi-area', `
      <p style="font-size:13px;color:var(--text2);line-height:1.7;margin-bottom:12px;">${DOM.esc(d.oi_interpretation || '')}</p>
      ${(d.oi_levels || []).map(l =>
      `<div class="wl-item">
          <div><div class="wl-sym">${DOM.esc(l.strike)}</div><div class="wl-sub">${DOM.esc(l.type)} — ${DOM.esc(l.note)}</div></div>
          <div class="badge ${l.type === 'PE' ? 'badge-buy' : 'badge-sell'}">${l.type === 'PE' ? 'SUPPORT' : 'RESIST'}</div>
        </div>`
    ).join('')}
      <div class="anote" style="margin-top:10px;">◉ ${DOM.esc(d.recommendation || '')}</div>`);

  } catch (e) { console.error(e); }
  hideOv();
}

/* ═══════════════════════════════════════════
   MODULE: TAB 5 — SECTORS
═══════════════════════════════════════════ */
export async function loadSectors() {
  showOv('SCANNING SECTORS...');
  try {
    const prompt = `Fetch current NSE sectoral index performance today: Nifty Bank, IT, Pharma, Auto, FMCG, Metal, Energy, Realty.
Respond ONLY in JSON:
{"sectors":[{"name":"BANKING","change":"+1.2%"}],"rotation_signal":"2-3 sentence rotation analysis","top_picks":[{"sector":"Banking","stock":"HDFC BANK","reason":"brief"}],"avoid":["sector1"]}`;

    const raw = await callClaude(prompt, CONFIG.ANALYST_PERSONA);
    const d = extractJson(raw);
    if (!d?.sectors) throw new Error('parse');

    DOM.setHtml('sector-grid', d.sectors.map(s => {
      const p = parseFloat((s.change || '0').replace('%', ''));
      // class names must match styles.css: .sbox with .s-su/.s-u/.s-n/.s-d/.s-sd heat colours, .sn name, .sc change
      const c = p > 1.5 ? 's-su' : p > 0.3 ? 's-u' : p > -0.3 ? 's-n' : p > -1.5 ? 's-d' : 's-sd';
      return `<div class="sbox ${c}" >
        <div class="sn">${DOM.esc(s.name)}</div>
        <div class="sc">${DOM.esc(s.change || '--')}</div>
      </div>`;
    }).join(''));

    DOM.setHtml('rotation-area', `
      <p style="font-size:13px;color:var(--text2);line-height:1.7;">${DOM.esc(d.rotation_signal || '')}</p>
      <div style="margin-top:8px;display:flex;flex-wrap:wrap;gap:6px;">${(d.avoid || []).map(s => `<span class="tag" style="color:var(--down);border-color:rgba(231,76,60,0.3)">AVOID: ${DOM.esc(s)}</span>`).join('')}</div>`);

    DOM.setHtml('sector-picks', (d.top_picks || []).map(p =>
      `<div class="wl-item" >
        <div><div class="wl-sym">${DOM.esc(p.stock)}</div><div class="wl-sub">${DOM.esc(p.sector)}</div></div>
        <div style="font-size:10px;color:var(--text3);max-width:130px;text-align:right;">${DOM.esc(p.reason || '')}</div>
        <div class="badge badge-buy">PICK</div>
      </div>`
    ).join(''));
  } catch (e) { console.error(e); }
  hideOv();
}
