# BTC AI Trader — Telegram

Telegram bot for BTC/USDT market monitoring, technical analysis and alerts.

## Current scope
- Public Binance market data only (no API key required).
- Closed-candle EMA20/EMA50 and RSI analysis on 5m, 15m and 1h.
- Telegram commands: `/start`, `/price`, `/analyze`, `/watch`, `/stop`.
- SQLite subscriber list and Render health endpoint at `/health`.
- Analysis and alerts only. This version does not place, modify or close orders.

The score is a directional confluence score, **not** a probability of profit or win rate.

## Run locally
1. Use Python 3.11 or newer.
2. Install dependencies: `pip install -r requirements.txt`.
3. Copy `.env.example` to `.env` and set `TELEGRAM_BOT_TOKEN`.
4. Export the environment variables in your shell, then run `python main.py`.

Never commit your real Telegram token or exchange credentials.

## Deploy on Render
1. Create a new Web Service from this repository.
2. Render can read `render.yaml`; choose the Free plan for initial testing.
3. Add `TELEGRAM_BOT_TOKEN` in Render Environment as a secret.
4. Deploy and check `/health`.
5. Open the Telegram bot and send `/start`, then `/analyze` or `/watch`.

## Availability note
Render Free web services may spin down after inactivity and are not a guaranteed 24/7 worker. Continuous operation requires an always-on hosting plan or another continuously running host. The bot resumes when the service starts again.

## Risk and data notes
This is an experimental technical-analysis tool, not financial advice. Crypto markets are volatile. Backtest and paper-test any strategy independently; no signal guarantees a result. Binance public endpoints can be rate-limited or unavailable.
