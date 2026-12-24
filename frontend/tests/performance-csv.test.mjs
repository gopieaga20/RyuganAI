import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.window ??= { location: { hostname: 'localhost', port: '8001', protocol: 'http:', origin: 'http://localhost:8001' } };
const { perfCsv } = await import('../js/autotrade.js');

test('the download is the table on screen as CSV', () => {
  const row = { strategy: 'VWAP, "SR"', signals: 3, target: 2, stop: 1, other: 0, pending: 0, win_rate: 66.7, avg_r: 1, net_r: -3, paper_trades: 0, paper_pnl: 0 };
  const [head, line, end] = perfCsv([row, ]).split('\r\n');
  assert.equal(head, 'Strategy,Signals,Target,Stop,Other,Open,Win %,Avg R,Net R,Paper trades,Paper P&L');
  assert.equal(line, '"VWAP, ""SR""",3,2,1,0,0,66.7,1,-3,0,');          // a negative number stays a number; no paper trades: no P&L
  assert.equal(end, '');
  assert.ok(perfCsv([{ ...row, strategy: '=1+1', paper_trades: 2, paper_pnl: -40 }]).includes("'=1+1,3,2,1,0,0,66.7,1,-3,2,-40"));
});
