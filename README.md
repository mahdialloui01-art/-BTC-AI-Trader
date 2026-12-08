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
- At most one open position at a time; the scanner may continue monitoring for the next setup.
- Volume is rounded down to the broker's volume step. If the broker minimum lot would exceed $0.30 risk, the plan is rejected.
- No martingale or loss-recovery size increases.
- The demo-server helper fails closed unless the server name explicitly contains `Demo`.

This is a risk-calculation foundation only. It is **not yet connected to XM/MT5**, does not receive XM contract specifications, and cannot open or close trades. The current market feed and analysis still use Binance BTCUSDT, not XM BTCUSD. Do not enable live execution. An MT5 EA/bridge, XM quote synchronization, broker-spec validation, and backtest/forward-test results are required before any automated demo execution.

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
Render Free web services may spin down after inactivity and are not a guaranteed 24/7 worker. Continuous operation requires an always-on host/VPS.

## Risk and data notes
This is an experimental technical-analysis tool, not financial advice. Crypto markets are volatile. Backtest and paper-test any strategy independently; no signal guarantees a result. Binance public endpoints can be rate-limited or unavailable.
