# BTC AI Trader — Binance → XM MT5 EA

## Current implementation status
- Telegram/Render service remains analysis-only.
- `Experts/BTC_AI_Binance_XM.mq5` is a local MT5 Expert Advisor source.
- Binance public BTCUSDT closed M1 and M5 candles are the **only signal-analysis feed**.
- The EA can submit orders only through the attached XM MT5 terminal on BTCUSD.
- Account guard requires both exact server `XMGlobal-MT5 2` and MT5 `ACCOUNT_TRADE_MODE_DEMO`.
- No Binance API key, Telegram token, XM password, or broker credentials are embedded.
- EA default is `EnableDemoTrading=false` (safe mode). It must be compiled and verified in MetaEditor before any trading is enabled.

## Install and validate on Windows
1. Open XM MT5 Desktop and sign in to the **Demo** account on `XMGlobal-MT5 2`.
2. In MT5: File → Open Data Folder → MQL5 → Experts. Copy `BTC_AI_Binance_XM.mq5` there.
3. Open MetaEditor, compile the EA, and resolve any compiler errors before attaching it.
4. In MT5: Tools → Options → Expert Advisors → allow WebRequest for:
   `https://api.binance.com`
5. Open the broker's `BTCUSD` chart, attach the EA, enable Algo Trading, and keep MT5 Desktop/PC running.
6. Keep `EnableDemoTrading=false` for initial checks. Confirm the Experts log reports the expected demo server and Binance candle retrieval. The chart has local START and STOP buttons: START arms new demo entries only after the XM demo guard passes; STOP prevents new entries. STOP does not manually close existing positions; their broker-side SL/TP remain active. Do not press START until the EA is compiled, broker symbol contract details and volume minimums are checked, and strategy tests are completed.
7. For a controlled demo forward test only, set `EnableDemoTrading=true` in EA inputs after the checks above.

## Strategy and safety controls
- M1 entry, M5 confirmation, using EMA20/EMA50 + RSI on closed Binance candles.
- ATR-based stop distance; position size uses MT5 `OrderCalcProfit` and symbol volume min/max/step.
- Rejects if broker minimum volume would exceed $0.30 estimated loss.
- $2.00 gross profit close target; closes early on confirmed opposite M1/M5 signal.
- No martingale. Maximum concurrent positions by account balance: 3 (<$50), 4 ($50–99.99), 5 ($100–149.99), 6 ($150–199.99), 7 ($200–299.99), 8 ($300–499.99), 10 ($500+).
- Blocks stale Binance M1/M5 candle batches, and blocks if Binance/XM price basis exceeds 0.35% or spread exceeds the configured points threshold.
- Estimated round-trip commission defaults to $1.00 per lot; verify XM's actual commission and set the input conservatively. Slippage is not guaranteed by the requested deviation setting.
- This EA uses MT5 WebRequest, which is not available to Expert Advisors in the Strategy Tester. This source therefore cannot provide a valid historical backtest inside MT5 yet; add a separate offline historical-data adapter before using Strategy Tester results. The on-chart START/STOP controls are local to the MT5 chart. Telegram remote START/STOP is not implemented; Telegram `/stop` still stops alerts only. Disable Algo Trading or remove the EA to stop new entries. Existing positions remain subject to their SL/TP; manually manage them if required.
- It is not proven profitable. Run realistic backtests and at least 2 weeks or 200 demo trades, whichever takes longer, before assessing results. No win-rate or profit is guaranteed.

## Important
Binance BTCUSDT and XM BTCUSD are different instruments/quotes and can diverge. The basis gate is only a simple safeguard, not a guarantee of synchronized execution. Broker contract specifications, tick values, swap, commission, market execution, and minimum stop distances can vary. Do not use on a real account.
