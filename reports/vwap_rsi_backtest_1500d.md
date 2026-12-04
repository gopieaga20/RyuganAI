# VWAP + RSI backtest

Generated 2026-12-04 by `DATA=1500d MAXPOS=99 node tools/bt_strategies.mjs vwaprsi` (engine with the same-candle re-entry fix). 35 symbols, 15-minute candles, 2022-10-10 to 2026-11-13.

**Rule.** BUY CE when price is above the day's VWAP AND RSI(14) is 55-75; BUY PE when below VWAP AND RSI 25-45. Signal on a candle close, filled at the next open, ADX >= 20 unless stated; ATM option, 10,000 Rs premium, stop -30% / target +30%, squared off at 15:15, one position per symbol; **modelled option prices** (volatility-scaled premium, spread 0/1/2%). p = against a coin flip on the same entry candles.

| Rule | Spread | Signals | Trades | Avg Rs/trade | PF | Win | First 60% / last 40% | Coin flip | p | Quarters + | Move 1h (bps) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| VWAP + RSI agree (entries 10:15-14:30) | No spread | 208830 | 34849 | **-39** | 0.95 | 49% | -39 / -39 | -49 | 0.150 | 3 of 17 | 1.0 |
| VWAP + RSI agree (entries 10:15-14:30) | 1% spread | 208830 | 34849 | **-139** | 0.83 | 46% | -139 / -139 | -156 | 0.048 | 0 of 17 | 1.0 |
| VWAP + RSI agree (entries 10:15-14:30) | 2% spread | 208830 | 34849 | **-239** | 0.73 | 44% | -239 / -239 | -258 | 0.031 | 0 of 17 | 1.0 |
| VWAP + RSI, entries from 09:30 | No spread | 236593 | 38464 | **-59** | 0.93 | 48% | -59 / -58 | -57 | 0.563 | 4 of 17 | 0.8 |
| VWAP + RSI, entries from 09:30 | 1% spread | 236593 | 38464 | **-159** | 0.82 | 46% | -159 / -158 | -155 | 0.648 | 0 of 17 | 0.8 |
| VWAP + RSI, entries from 09:30 | 2% spread | 236593 | 38464 | **-259** | 0.73 | 44% | -259 / -258 | -262 | 0.379 | 0 of 17 | 0.8 |
| VWAP + RSI, entries from 11:30 | No spread | 158071 | 30312 | **-3** | 1.00 | 49% | -2 / -4 | -47 | 0.000 | 9 of 17 | 1.4 |
| VWAP + RSI, entries from 11:30 | 1% spread | 158071 | 30312 | **-103** | 0.86 | 46% | -102 / -104 | -146 | 0.000 | 1 of 17 | 1.4 |
| VWAP + RSI, entries from 11:30 | 2% spread | 158071 | 30312 | **-203** | 0.74 | 43% | -202 / -204 | -248 | 0.000 | 0 of 17 | 1.4 |
| VWAP + RSI, no ADX filter | No spread | 309671 | 43098 | **-43** | 0.94 | 49% | -41 / -47 | -61 | 0.024 | 2 of 17 | 0.8 |
| VWAP + RSI, no ADX filter | 1% spread | 309671 | 43098 | **-143** | 0.83 | 46% | -141 / -147 | -154 | 0.128 | 0 of 17 | 0.8 |
| VWAP + RSI, no ADX filter | 2% spread | 309671 | 43098 | **-243** | 0.73 | 44% | -241 / -247 | -259 | 0.040 | 0 of 17 | 0.8 |
| VWAP + RSI, Nifty + Bank Nifty only | No spread | 11957 | 2949 | **18** | 1.02 | 51% | 15 / 23 | -90 | 0.011 | 9 of 17 | 0.9 |
| VWAP + RSI, Nifty + Bank Nifty only | 1% spread | 11957 | 2949 | **-82** | 0.93 | 50% | -85 / -77 | -151 | 0.072 | 6 of 17 | 0.9 |
| VWAP + RSI, Nifty + Bank Nifty only | 2% spread | 11957 | 2949 | **-182** | 0.86 | 49% | -185 / -177 | -291 | 0.010 | 5 of 17 | 0.9 |
| VWAP + RSI, Nifty + Bank Nifty only, from 11:30 | No spread | 9125 | 2403 | **99** | 1.09 | 52% | 81 / 124 | -81 | 0.000 | 10 of 17 | 1.4 |
| VWAP + RSI, Nifty + Bank Nifty only, from 11:30 | 1% spread | 9125 | 2403 | **-1** | 1.00 | 51% | -19 / 24 | -168 | 0.000 | 9 of 17 | 1.4 |
| VWAP + RSI, Nifty + Bank Nifty only, from 11:30 | 2% spread | 9125 | 2403 | **-101** | 0.91 | 49% | -119 / -76 | -248 | 0.002 | 6 of 17 | 1.4 |
| EMA 9 + VWAP + RSI agree (the core of the new setup) | No spread | 187798 | 34244 | **-43** | 0.94 | 48% | -46 / -39 | -50 | 0.246 | 4 of 17 | 0.9 |
| EMA 9 + VWAP + RSI agree (the core of the new setup) | 1% spread | 187798 | 34244 | **-143** | 0.83 | 46% | -146 / -139 | -156 | 0.101 | 0 of 17 | 0.9 |
| EMA 9 + VWAP + RSI agree (the core of the new setup) | 2% spread | 187798 | 34244 | **-243** | 0.72 | 43% | -246 / -239 | -258 | 0.073 | 0 of 17 | 0.9 |
| EMA 9 + VWAP + RSI, from 11:30 | No spread | 137597 | 29606 | **-6** | 0.99 | 49% | -9 / 0 | -43 | 0.000 | 9 of 17 | 1.2 |
| EMA 9 + VWAP + RSI, from 11:30 | 1% spread | 137597 | 29606 | **-106** | 0.85 | 46% | -109 / -100 | -149 | 0.000 | 0 of 17 | 1.2 |
| EMA 9 + VWAP + RSI, from 11:30 | 2% spread | 137597 | 29606 | **-206** | 0.73 | 43% | -209 / -200 | -255 | 0.000 | 0 of 17 | 1.2 |
| Reference: VWAP alone from 11:30 | No spread | 314465 | 36029 | **17** | 1.02 | 49% | 22 / 8 | -53 | 0.000 | 10 of 17 | 1.5 |
| Reference: VWAP alone from 11:30 | 1% spread | 314465 | 36029 | **-83** | 0.89 | 47% | -78 / -92 | -147 | 0.000 | 2 of 17 | 1.5 |
| Reference: VWAP alone from 11:30 | 2% spread | 314465 | 36029 | **-183** | 0.78 | 44% | -178 / -192 | -252 | 0.000 | 0 of 17 | 1.5 |
| Reference: RSI alone | No spread | 273489 | 37456 | **-73** | 0.91 | 48% | -73 / -73 | -51 | 0.984 | 2 of 17 | 0.4 |
| Reference: RSI alone | 1% spread | 273489 | 37456 | **-173** | 0.80 | 46% | -173 / -173 | -160 | 0.907 | 0 of 17 | 0.4 |
| Reference: RSI alone | 2% spread | 273489 | 37456 | **-273** | 0.71 | 43% | -273 / -273 | -254 | 0.972 | 0 of 17 | 0.4 |
| Reference: random direction | No spread | 63575 | 32128 | **-33** | 0.96 | 49% | -58 / 4 | -45 | 0.123 | 4 of 17 | 0.4 |
| Reference: random direction | 1% spread | 63575 | 32128 | **-133** | 0.83 | 46% | -158 / -96 | -157 | 0.009 | 0 of 17 | 0.4 |
| Reference: random direction | 2% spread | 63575 | 32128 | **-233** | 0.73 | 44% | -258 / -196 | -251 | 0.039 | 0 of 17 | 0.4 |

## Detail: VWAP + RSI, 1% spread

- Symbols profitable: 2 of 35. Best: MAZDOCK 34740 (970), ^NSEI 8413 (1368), SBIN -36516 (969), ONGC -62197 (961), NTPC -70561 (1017). Worst: ^NSEBANK -249884 (1581), INFY -241145 (943), POWERGRID -238649 (947), KOTAKBANK -225338 (953), HINDALCO -215348 (977).
- By year: 2022 1862 trades, -187 Rs | 2023 8126 trades, -140 Rs | 2024 8854 trades, -128 Rs | 2025 8362 trades, -140 Rs | 2026 7645 trades, -138 Rs
- BUY CE: 17498 trades, -144 Rs | BUY PE: 17351 trades, -133 Rs | indices: 2949 trades, -82 Rs | stocks: 31900 trades, -144 Rs
- Exits: SQ 25212, SL 4804, TP 4833

