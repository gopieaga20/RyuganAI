# Six-part setup backtest: S/R, previous OHLC, RSI, EMA 9 + VWAP, trend line, chart pattern

Generated 2026-12-04 by `DATA=1500d MAXPOS=99 node tools/bt_strategies.mjs setup6` (engine with the same-candle re-entry fix). 35 symbols, 15-minute candles, 2022-10-10 to 2026-11-13. Rules in `frontend/js/setup.js` (+ RSI and S/R from strategies.js / sr.js).

**Call rule (checklist).** EMA 9 + VWAP and RSI must both point the same way; of support/resistance, previous-day OHLC, trend line and chart pattern at least 2 must agree and none may point the other way. Signal on a candle close, filled at the next open, entries 10:15-14:30 IST unless stated, ADX >= 20 unless stated; ATM option, 10,000 Rs premium, stop -30% / target +30%, squared off at 15:15, one position per symbol; **modelled option prices** (volatility-scaled premium, spread 0/1/2%). p = against a coin flip on the same entry candles.

| Rule | Spread | Signals | Trades | Avg Rs/trade | PF | Win | First 60% / last 40% | Coin flip | p | Quarters + | Move 1h (bps) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| SETUP: EMA9+VWAP and RSI agree, 2+ of S/R, prev OHLC, trend line, pattern, none against | No spread | 77822 | 23243 | **-62** | 0.92 | 48% | -72 / -47 | -52 | 0.798 | 4 of 17 | 0.8 |
| SETUP: EMA9+VWAP and RSI agree, 2+ of S/R, prev OHLC, trend line, pattern, none against | 1% spread | 77822 | 23243 | **-162** | 0.80 | 45% | -172 / -147 | -145 | 0.928 | 0 of 17 | 0.8 |
| SETUP: EMA9+VWAP and RSI agree, 2+ of S/R, prev OHLC, trend line, pattern, none against | 2% spread | 77822 | 23243 | **-262** | 0.70 | 43% | -272 / -247 | -244 | 0.939 | 0 of 17 | 0.8 |
| ... entries from 09:30 | No spread | 92483 | 26926 | **-79** | 0.91 | 48% | -84 / -70 | -57 | 0.968 | 2 of 17 | 0.5 |
| ... entries from 09:30 | 1% spread | 92483 | 26926 | **-179** | 0.80 | 45% | -184 / -170 | -147 | 0.996 | 0 of 17 | 0.5 |
| ... entries from 09:30 | 2% spread | 92483 | 26926 | **-279** | 0.71 | 43% | -284 / -270 | -256 | 0.974 | 0 of 17 | 0.5 |
| ... entries from 11:30 | No spread | 53995 | 18580 | **-30** | 0.95 | 48% | -32 / -28 | -35 | 0.347 | 6 of 17 | 0.9 |
| ... entries from 11:30 | 1% spread | 53995 | 18580 | **-130** | 0.82 | 45% | -132 / -128 | -154 | 0.025 | 1 of 17 | 0.9 |
| ... entries from 11:30 | 2% spread | 53995 | 18580 | **-230** | 0.70 | 42% | -232 / -228 | -238 | 0.258 | 0 of 17 | 0.9 |
| ... without the ADX >= 20 filter | No spread | 111081 | 30930 | **-68** | 0.91 | 48% | -76 / -55 | -58 | 0.831 | 3 of 17 | 0.6 |
| ... without the ADX >= 20 filter | 1% spread | 111081 | 30930 | **-168** | 0.79 | 45% | -176 / -155 | -157 | 0.859 | 0 of 17 | 0.6 |
| ... without the ADX >= 20 filter | 2% spread | 111081 | 30930 | **-268** | 0.69 | 43% | -276 / -255 | -247 | 0.979 | 0 of 17 | 0.6 |
| ... Nifty + Bank Nifty only | No spread | 4566 | 1715 | **-52** | 0.96 | 49% | -115 / 44 | -86 | 0.292 | 8 of 17 | 0.9 |
| ... Nifty + Bank Nifty only | 1% spread | 4566 | 1715 | **-152** | 0.88 | 48% | -215 / -56 | -176 | 0.350 | 5 of 17 | 0.9 |
| ... Nifty + Bank Nifty only | 2% spread | 4566 | 1715 | **-252** | 0.81 | 47% | -315 / -156 | -291 | 0.264 | 4 of 17 | 0.9 |
| ... Nifty + Bank Nifty only, from 09:30 | No spread | 5451 | 2047 | **-92** | 0.93 | 49% | -129 / -35 | -44 | 0.796 | 10 of 17 | 0.4 |
| ... Nifty + Bank Nifty only, from 09:30 | 1% spread | 5451 | 2047 | **-192** | 0.85 | 48% | -229 / -135 | -156 | 0.732 | 5 of 17 | 0.4 |
| ... Nifty + Bank Nifty only, from 09:30 | 2% spread | 5451 | 2047 | **-292** | 0.79 | 47% | -329 / -235 | -291 | 0.508 | 1 of 17 | 0.4 |
| Looser: 1+ of the other four | No spread | 137081 | 30671 | **-56** | 0.93 | 48% | -56 / -57 | -57 | 0.470 | 3 of 17 | 0.7 |
| Looser: 1+ of the other four | 1% spread | 137081 | 30671 | **-156** | 0.81 | 46% | -156 / -157 | -154 | 0.604 | 0 of 17 | 0.7 |
| Looser: 1+ of the other four | 2% spread | 137081 | 30671 | **-256** | 0.71 | 43% | -256 / -257 | -259 | 0.399 | 0 of 17 | 0.7 |
| Stricter: 3+ of the other four | No spread | 16272 | 9192 | **-67** | 0.91 | 47% | -72 / -59 | -58 | 0.685 | 5 of 17 | 1.1 |
| Stricter: 3+ of the other four | 1% spread | 16272 | 9192 | **-167** | 0.79 | 44% | -172 / -159 | -151 | 0.810 | 1 of 17 | 1.1 |
| Stricter: 3+ of the other four | 2% spread | 16272 | 9192 | **-267** | 0.69 | 42% | -272 / -259 | -247 | 0.857 | 0 of 17 | 1.1 |
| Core only: EMA9+VWAP and RSI agree | No spread | 187798 | 34244 | **-43** | 0.94 | 48% | -46 / -39 | -61 | 0.044 | 4 of 17 | 0.9 |
| Core only: EMA9+VWAP and RSI agree | 1% spread | 187798 | 34244 | **-143** | 0.83 | 46% | -146 / -139 | -156 | 0.097 | 0 of 17 | 0.9 |
| Core only: EMA9+VWAP and RSI agree | 2% spread | 187798 | 34244 | **-243** | 0.72 | 43% | -246 / -239 | -244 | 0.474 | 0 of 17 | 0.9 |
| Part: EMA9 + VWAP | No spread | 379912 | 42054 | **-26** | 0.97 | 49% | -20 / -34 | -55 | 0.001 | 4 of 17 | 1.2 |
| Part: EMA9 + VWAP | 1% spread | 379912 | 42054 | **-126** | 0.86 | 47% | -120 / -134 | -160 | 0.000 | 0 of 17 | 1.2 |
| Part: EMA9 + VWAP | 2% spread | 379912 | 42054 | **-226** | 0.76 | 44% | -220 / -234 | -260 | 0.000 | 0 of 17 | 1.2 |
| Part: previous day OHLC | No spread | 399268 | 41392 | **-70** | 0.92 | 48% | -71 / -68 | -55 | 0.929 | 3 of 17 | 0.2 |
| Part: previous day OHLC | 1% spread | 399268 | 41392 | **-170** | 0.82 | 46% | -171 / -168 | -161 | 0.823 | 1 of 17 | 0.2 |
| Part: previous day OHLC | 2% spread | 399268 | 41392 | **-270** | 0.72 | 44% | -271 / -268 | -253 | 0.956 | 0 of 17 | 0.2 |
| Part: trend line | No spread | 230702 | 33087 | **-74** | 0.91 | 48% | -71 / -77 | -59 | 0.917 | 1 of 17 | 0.4 |
| Part: trend line | 1% spread | 230702 | 33087 | **-174** | 0.80 | 45% | -171 / -177 | -156 | 0.950 | 0 of 17 | 0.4 |
| Part: trend line | 2% spread | 230702 | 33087 | **-274** | 0.70 | 43% | -271 / -277 | -258 | 0.936 | 0 of 17 | 0.4 |
| Part: chart pattern | No spread | 58573 | 25902 | **-7** | 0.99 | 49% | 1 / -19 | -57 | 0.000 | 6 of 17 | 1.0 |
| Part: chart pattern | 1% spread | 58573 | 25902 | **-107** | 0.86 | 46% | -99 / -119 | -159 | 0.000 | 0 of 17 | 1.0 |
| Part: chart pattern | 2% spread | 58573 | 25902 | **-207** | 0.75 | 44% | -199 / -219 | -252 | 0.000 | 0 of 17 | 1.0 |
| Part: support / resistance | No spread | 45575 | 19514 | **-107** | 0.86 | 47% | -117 / -92 | -45 | 1.000 | 0 of 17 | -0.2 |
| Part: support / resistance | 1% spread | 45575 | 19514 | **-207** | 0.75 | 44% | -217 / -192 | -153 | 1.000 | 0 of 17 | -0.2 |
| Part: support / resistance | 2% spread | 45575 | 19514 | **-307** | 0.66 | 42% | -317 / -292 | -263 | 1.000 | 0 of 17 | -0.2 |
| Reference: VWAP alone from 11:30 (current default) | No spread | 314465 | 36029 | **17** | 1.02 | 49% | 22 / 8 | -61 | 0.000 | 10 of 17 | 1.5 |
| Reference: VWAP alone from 11:30 (current default) | 1% spread | 314465 | 36029 | **-83** | 0.89 | 47% | -78 / -92 | -151 | 0.000 | 2 of 17 | 1.5 |
| Reference: VWAP alone from 11:30 (current default) | 2% spread | 314465 | 36029 | **-183** | 0.78 | 44% | -178 / -192 | -256 | 0.000 | 0 of 17 | 1.5 |
| Reference: random direction | No spread | 63575 | 32128 | **-33** | 0.96 | 49% | -58 / 4 | -54 | 0.020 | 4 of 17 | 0.4 |
| Reference: random direction | 1% spread | 63575 | 32128 | **-133** | 0.83 | 46% | -158 / -96 | -156 | 0.012 | 0 of 17 | 0.4 |
| Reference: random direction | 2% spread | 63575 | 32128 | **-233** | 0.73 | 44% | -258 / -196 | -256 | 0.011 | 0 of 17 | 0.4 |

## Detail: the setup, 1% spread

- Symbols profitable: 0 of 35. Best: MAZDOCK -30730 (660), ^NSEI -38424 (813), ITC -42805 (657), WIPRO -46113 (604), BAJAJFINSV -57033 (675). Worst: ^NSEBANK -222535 (902), POWERGRID -222047 (618), KOTAKBANK -188109 (672), HINDUNILVR -172652 (638), HCLTECH -161106 (595).
- By year: 2022 1214 trades, -283 Rs | 2023 5496 trades, -153 Rs | 2024 5869 trades, -187 Rs | 2025 5644 trades, -133 Rs | 2026 5020 trades, -147 Rs
- BUY CE: 11926 trades, -171 Rs | BUY PE: 11317 trades, -153 Rs | indices: 1715 trades, -152 Rs | stocks: 21528 trades, -163 Rs
- Exits: SQ 17208, SL 3027, TP 3008

