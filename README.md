# BTC AI Trader — Telegram

Telegram bot for BTC market monitoring, technical analysis and alerts.

## Current scope
- Public Binance market data only (no API key required).
- Closed-candle EMA20/EMA50 and RSI analysis on 5m, 15m and 1h.
- Telegram commands: `/start`, `/price`, `/analyze`, `/watch`, `/stop`.
- SQLite subscriber list and Render health endpoint at `/health`.
- Analysis and alerts only. This version does not place, modify or close orders.

## Demo risk-management foundation
The `risk_manager.py` module defines the requested demo-first controls:
- Maximum estimated stop-loss risk: **$0.30 per position**.
- Profit target: **$2.00**, with early exit on confirmed reversal or invalidated momentum.
- Balance-based simultaneous-position cap: 3 below $50; 4 at $50–99.99; 5 at $100–149.99; 6 at $150–199.99; 7 at $200–299.99; 8 at $300–499.99; 10 at $500+.
- The analysis loop scans continuously at the configured interval even when no Telegram subscriber has enabled alerts.
- Volume is rounded down to the broker's volume step. If the broker minimum lot would exceed $0.30 risk, the plan is rejected.
- No martingale or loss-recovery size increases.
- The MT5 safety gate requires the exact server `XMGlobal-MT5 2` **and** the terminal-reported account trade mode `DEMO` (`ACCOUNT_TRADE_MODE_DEMO`). The server label by itself is not proof of a demo account.

This is a risk-calculation foundation only. The position cap function must be given the current XM account balance by a future MT5 adapter. The exact server name is configured as `XMGlobal-MT5 2`, but this branch is **not yet connected to XM/MT5** and cannot independently verify the account trade mode until the MT5 adapter supplies `ACCOUNT_TRADE_MODE_DEMO`. It does not receive XM contract specifications and cannot open or close trades. The current market feed and analysis still use Binance BTCUSDT, not XM BTCUSD. Do not enable live execution. An MT5 EA/bridge, XM quote synchronization, broker-spec validation, and backtest/forward-test results are required before any automated demo execution.

The score is a directional confluence score, **not** a probability of profit or win rate.

## Run locally
1. Use Python 3.11 or newer.
2. Install dependencies: `pip install -r requirements.txt`.
3. Set `TELEGRAM_BOT_TOKEN` as an environment variable.
4. Run `python main.py`.

Run the risk module tests with `python -m unittest discover -s tests`.

Never commit your real Telegram token or broker credentials.

## Deploy on Render
1. Create a Web Service from this repository.
2. Add `TELEGRAM_BOT_TOKEN` in Render Environment as a secret.
3. Deploy and check `/health`.

## Availability note
Render Free web services may spin down after inactivity and are not a guaranteed 24/7 worker. The loop now scans continuously while the process is running, but guaranteed 24/7 operation requires an always-on host/VPS. This code change alone does not provision a VPS.

## Risk and data notes
This is an experimental technical-analysis tool, not financial advice. Crypto markets are volatile. Backtest and paper-test any strategy independently; no signal guarantees a result. Binance public endpoints can be rate-limited or unavailable.
