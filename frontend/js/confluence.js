'use strict';
/* Screener page, top card: the intraday scan of the scan list (backend/confluence.py). All numbers come from the server. */
import { CONFIG } from './config.js';
import { DOM } from './dom-utils.js';
import { rowsHtml, statusText, rejectedList } from './confluence-utils.js';

const $ = id => document.getElementById(id);
const url = path => (CONFIG.PROXY_BASE || '') + '/api/confluence' + path;
let timer = null;

export async function refreshConfluence() {
  clearTimeout(timer);
  let data;
  try {
    const res = await fetch(url(''), { cache: 'no-store' });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    data = await res.json();
  } catch (e) { DOM.setText('cf-status', 'Could not load the scan: ' + e.message); return; }
  DOM.setText('cf-status', statusText(data));
  $('cf-run').disabled = data.running;
  const r = data.result;
  if (r) {
    const open = $('cf-rejected')?.open ? ' open' : '';
    const rejected = rejectedList(r.rejected);
    $('cf-out').innerHTML = rowsHtml('CE (long)', r.ce, DOM.esc) + rowsHtml('PE (short)', r.pe, DOM.esc)
      + (rejected.length ? `<details id="cf-rejected"${open} class="sc-s" style="margin-top:8px"><summary>Rejected (${rejected.length}), with the reason</summary>
        ${rejected.map(([s, why]) => `<div><b>${DOM.esc(s)}</b>: ${DOM.esc(why)}</div>`).join('')}</details>` : '');
  }
  if ($('tab-screener')?.classList.contains('active')) timer = setTimeout(refreshConfluence, data.running ? 4000 : 60000);
}

export function initConfluence() {
  $('cf-run').addEventListener('click', async () => {
    $('cf-run').disabled = true;
    DOM.setText('cf-status', 'Starting…');
    try {
      const res = await fetch(url('/run'), { method: 'POST' });
      if (!res.ok && res.status !== 409) throw new Error(`HTTP ${res.status}`);
    } catch (e) { DOM.setText('cf-status', 'Could not start the scan: ' + e.message); $('cf-run').disabled = false; return; }
    setTimeout(refreshConfluence, 1000);
  });
}
