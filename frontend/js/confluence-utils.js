'use strict';
/* What the intraday scan card shows, without the page (tested in tests/confluence.test.mjs). */
const num = v => Number(v).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const clock = t => new Date(t * 1000).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit', hour12: false });

export const rejectedList = rejected => Object.entries(rejected || {}).sort(([a], [b]) => a.localeCompare(b));

export const hitText = hit => (hit && hit.signals ? `${Math.round(hit.rate * 100)}% (${hit.hits}/${hit.signals})` : 'no history');

export function statusText(data) {
  if (data.running) return 'Scanning…';
  if (data.error) return 'Last scan failed: ' + data.error;
  const r = data.result;
  if (!r) return 'Not scanned since the server started.';
  if (!r.checked) return 'Your scan list has no stock. Add stocks by switching on Paper trade or Telegram alerts on the Chart page.';
  const bar = r.bar_t ? `bar of ${clock(r.bar_t)}` : 'no closed bar';
  return `${r.passed} of ${r.checked} stocks passed · ${bar} · scanned ${clock(r.at)}`;
}

export function rowsHtml(title, rows, esc) {
  if (!rows?.length) return `<div class="sc-s" style="margin-top:10px"><b>${esc(title)}</b>: none</div>`;
  const body = rows.map(r => `<tr><td>${r.rank}</td><td><b>${esc(r.symbol)}</b> ${esc(r.side)}</td>
    <td>${r.atm == null ? '--' : esc(r.atm)} / ${r.otm == null ? '--' : esc(r.otm)}</td><td>${num(r.entry_low)} – ${num(r.entry_high)}</td>
    <td>${num(r.target_1)}</td><td>${num(r.invalidation)}</td><td>${r.score}</td><td>${esc(hitText(r.hit))}</td><td style="white-space:normal;min-width:220px">${esc(r.why)}</td></tr>`).join('');
  return `<div style="margin-top:10px"><b>${esc(title)}</b> <span class="sc-s">· UL = underlying price</span><div class="tbl-wrap" style="overflow-x:auto"><table class="dtbl"><thead><tr><th>#</th><th>Stock</th><th>ATM / next OTM</th>
    <th>Entry (UL)</th><th>Target 1 (UL)</th><th>Invalid (UL)</th><th>Score</th><th>Hit rate</th><th>Why</th></tr></thead><tbody>${body}</tbody></table></div></div>`;
}
