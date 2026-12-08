import asyncio
import hashlib
import hmac
import logging
import os
import sqlite3
from datetime import datetime, timezone, timedelta
import json

import httpx
from aiohttp import web
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("btc-ai-trader")
# Prevent HTTP client request URLs from exposing Telegram bot tokens in service logs.
logging.getLogger("httpx").setLevel(logging.WARNING)

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
BASE_URL = os.getenv("BINANCE_BASE_URL", "https://api.binance.com").rstrip("/")
INTERVAL = max(30, int(os.getenv("ANALYSIS_INTERVAL_SECONDS", "60")))
DB_PATH = os.getenv("DATABASE_PATH", "bot.sqlite3")
ALLOWED_IDS = {
    int(value.strip())
    for value in os.getenv("TELEGRAM_ALLOWED_USER_IDS", "").split(",")
    if value.strip().isdigit()
}
BRIDGE_SECRET = os.getenv("BRIDGE_SHARED_SECRET", "").strip()
SYMBOL = "BTCUSDT"
TIMEFRAMES = ("5m", "15m", "1h")


def db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS subscribers "
        "(chat_id INTEGER PRIMARY KEY, enabled INTEGER NOT NULL DEFAULT 1)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS control_state "
        "(chat_id INTEGER PRIMARY KEY, requested_state TEXT NOT NULL DEFAULT 'STOP')"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS bridge_command "
        "(id INTEGER PRIMARY KEY CHECK(id=1), state TEXT NOT NULL, updated_at TEXT NOT NULL)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS mt5_status "
        "(id INTEGER PRIMARY KEY CHECK(id=1), payload TEXT NOT NULL, updated_at TEXT NOT NULL)"
    )
    conn.execute(
        "INSERT OR IGNORE INTO bridge_command(id, state, updated_at) VALUES (1, 'IDLE', ?)",
        (datetime.now(timezone.utc).isoformat(),)
    )
    conn.commit()
    return conn


def authorized(update: Update) -> bool:
    user = update.effective_user
    return bool(user) and (not ALLOWED_IDS or user.id in ALLOWED_IDS)


async def get_klines(client: httpx.AsyncClient, interval: str, limit: int = 120):
    response = await client.get(
        f"{BASE_URL}/api/v3/klines",
        params={"symbol": SYMBOL, "interval": interval, "limit": limit},
    )
    response.raise_for_status()
    return response.json()


def ema(values, period):
    alpha = 2 / (period + 1)
    result = values[0]
    for value in values[1:]:
        result = alpha * value + (1 - alpha) * result
    return result


def rsi(values, period=14):
    changes = [values[i] - values[i - 1] for i in range(1, len(values))]
    gains = [max(x, 0) for x in changes[-period:]]
    losses = [max(-x, 0) for x in changes[-period:]]
    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))


def analyze(klines):
    # Exclude the currently forming candle to avoid premature signals.
    closed = klines[:-1]
    closes = [float(candle[4]) for candle in closed]
    if len(closes) < 60:
        raise ValueError("Not enough closed candles")
    fast = ema(closes[-60:], 20)
    slow = ema(closes[-60:], 50)
    momentum = rsi(closes)
    last = closes[-1]
    score = 50
    reasons = []

    if fast > slow:
        score += 20
        reasons.append("EMA20 أعلى من EMA50")
    else:
        score -= 20
        reasons.append("EMA20 أدنى من EMA50")

    if momentum >= 55:
        score += 15
        reasons.append(f"RSI إيجابي ({momentum:.1f})")
    elif momentum <= 45:
        score -= 15
        reasons.append(f"RSI سلبي ({momentum:.1f})")
    else:
        reasons.append(f"RSI محايد ({momentum:.1f})")

    if last > fast:
        score += 10
        reasons.append("السعر فوق EMA20")
    else:
        score -= 10
        reasons.append("السعر تحت EMA20")

    score = max(0, min(100, score))
    if score >= 75:
        signal = "ميل صعودي قوي"
    elif score <= 25:
        signal = "ميل هبوطي قوي"
    else:
        signal = "انتظار — لا توجد أفضلية كافية"

    return {
        "price": last,
        "rsi": momentum,
        "ema20": fast,
        "ema50": slow,
        "score": score,
        "signal": signal,
        "reasons": reasons,
    }


async def market_snapshot():
    timeout = httpx.Timeout(12.0)
    async with httpx.AsyncClient(timeout=timeout) as client:
        ticker = await client.get(
            f"{BASE_URL}/api/v3/ticker/price", params={"symbol": SYMBOL}
        )
        ticker.raise_for_status()
        result = {"spot": float(ticker.json()["price"]), "frames": {}}
        for timeframe in TIMEFRAMES:
            candles = await get_klines(client, timeframe)
            result["frames"][timeframe] = analyze(candles)
        return result


def format_report(snapshot):
    lines = [
        "₿ BTC AI Trader — تقرير السوق",
        f"السعر الفوري: {snapshot['spot']:,.2f} USDT",
        f"الوقت: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
        "",
    ]
    for timeframe, item in snapshot["frames"].items():
        lines.extend([
            f"📊 إطار {timeframe}",
            f"القراءة: {item['signal']}",
            f"قوة الميل: {item['score']}/100 (ليست نسبة نجاح)",
            f"RSI: {item['rsi']:.1f}",
            f"EMA20: {item['ema20']:,.2f} | EMA50: {item['ema50']:,.2f}",
            "الأسباب: " + "؛ ".join(item["reasons"]),
            "",
        ])
    lines.append("تنبيه: تحليل تجريبي/تعليمي، وليس توصية أو ضمان ربح. لا ينفذ هذا الإصدار أي أوامر تداول.")
    return "\n".join(lines)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not authorized(update):
        return
    dashboard_url = os.getenv("DASHBOARD_URL", "https://btc-ai-trader-ad42.onrender.com").rstrip("/")
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("▶️ START", callback_data="control:START"),
         InlineKeyboardButton("⏹ STOP", callback_data="control:STOP")],
        [InlineKeyboardButton("📡 STATUS", callback_data="control:STATUS"),
         InlineKeyboardButton("📊 REPORT", callback_data="control:REPORT")],
        [InlineKeyboardButton("فتح لوحة BTC المباشرة", url=dashboard_url)],
    ])
    await update.message.reply_text(
        "أهلاً بك في BTC AI Trader ₿\\n"
        "أزرار التحكم أدناه.\\n"
        "تنبيه: ربط أوامر Telegram بتنفيذ MT5 لم يكتمل بعد؛ الأزرار تسجل الطلب فقط حالياً.\\n\\n"
        "/analyze — تحليل BTC/USDT الآن\\n"
        "/price — السعر الحالي\\n"
        "/watch — تفعيل تنبيهات التحليل\\n"
        "/stop — إيقاف التنبيهات\\n"
        "/dashboard — رابط لوحة السوق\\n"
        "/help — المساعدة",
        reply_markup=keyboard,
    )


async def control_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query:
        return
    if not ALLOWED_IDS or not authorized(update):
        await query.answer("التحكم مقفول: عيّن TELEGRAM_ALLOWED_USER_IDS أولاً.", show_alert=True)
        return
    await query.answer()
    action = (query.data or "").split(":", 1)[-1]
    with db() as conn:
        row = conn.execute("SELECT payload, updated_at FROM mt5_status WHERE id=1").fetchone()
        status = json.loads(row[0]) if row else {}
        status_time = datetime.fromisoformat(row[1]) if row else None
        fresh = bool(status_time and (datetime.now(timezone.utc)-status_time).total_seconds() <= 25)
        if action == "START":
            if not BRIDGE_SECRET:
                message = "الربط غير مهيأ: مفتاح Bridge غير مضبوط في Render."
            elif not fresh:
                message = "لا يوجد اتصال MT5 حديث. افتح MT5 وشغّل EA وتأكد من إعداد WebRequest."
            elif status.get("server") != "XMGlobal-MT5 2" or status.get("account_mode") != "DEMO":
                message = "رفض START: الحساب المتصل ليس XMGlobal-MT5 2 DEMO."
            else:
                conn.execute("UPDATE bridge_command SET state='START', updated_at=? WHERE id=1",
                             (datetime.now(timezone.utc).isoformat(),))
                message = "تم إرسال START إلى MT5. سيبدأ فقط إذا بقيت شروط الحماية متحققة."
        elif action == "STOP":
            conn.execute("UPDATE bridge_command SET state='STOP', updated_at=? WHERE id=1",
                         (datetime.now(timezone.utc).isoformat(),))
            message = "تم إرسال STOP إلى MT5؛ يمنع الصفقات الجديدة ولا يغلق الصفقات المفتوحة."
        elif action == "STATUS":
            if not fresh:
                message = "MT5 غير متصل أو لم يرسل تحديثاً خلال 25 ثانية."
            else:
                message = (
                    f"MT5: متصل\\nالحساب: {status.get('server')} / {status.get('account_mode')}\\n"
                    f"الرصيد: {float(status.get('balance', 0)):.2f} USD | "
                    f"Equity: {float(status.get('equity', 0)):.2f} USD\\n"
                    f"الصفقات المفتوحة: {status.get('positions', 0)}\\n"
                    f"الحالة: {status.get('last_status', 'N/A')}\\n"
                    f"التحكم: {status.get('trading_armed', False)}"
                )
        elif action == "REPORT":
            if not fresh:
                message = "لا يوجد تقرير حديث: MT5 غير متصل."
            else:
                message = (
                    "📊 تقرير MT5 التجريبي\\n"
                    f"الرصيد: {float(status.get('balance', 0)):.2f} USD\\n"
                    f"Equity: {float(status.get('equity', 0)):.2f} USD\\n"
                    f"الصفقات المفتوحة: {status.get('positions', 0)}\\n"
                    f"السعر Binance: {float(status.get('binance_price', 0)):.2f}\\n"
                    f"آخر حالة: {status.get('last_status', 'N/A')}\\n"
                    "هذا تقرير الحالة الحالية وليس سجل أرباح تاريخي."
                )
        else:
            message = "أمر غير معروف."
    await query.message.reply_text(message)


async def myid_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if user:
        await update.message.reply_text(f"Telegram ID: {user.id}\\nأضف هذا الرقم إلى Render في TELEGRAM_ALLOWED_USER_IDS.")


async def dashboard_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not authorized(update):
        return
    url = os.getenv("DASHBOARD_URL", "https://btc-ai-trader-ad42.onrender.com").rstrip("/")
    keyboard = InlineKeyboardMarkup([[InlineKeyboardButton("فتح لوحة BTC المباشرة", url=url)]])
    await update.message.reply_text("لوحة السعر والتحليل المباشر:", reply_markup=keyboard)


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if authorized(update):
        await start(update, context)


async def analyze_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not authorized(update):
        return
    await update.message.reply_text("جاري تحليل BTC/USDT...")
    try:
        snapshot = await market_snapshot()
        await update.message.reply_text(format_report(snapshot))
    except Exception as exc:
        log.exception("Analysis failed")
        await update.message.reply_text(f"تعذر جلب البيانات حالياً: {type(exc).__name__}")


async def price_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not authorized(update):
        return
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.get(
                f"{BASE_URL}/api/v3/ticker/price", params={"symbol": SYMBOL}
            )
            response.raise_for_status()
            price = float(response.json()["price"])
        await update.message.reply_text(f"BTC/USDT: {price:,.2f} USDT")
    except Exception as exc:
        log.exception("Price request failed")
        await update.message.reply_text(f"تعذر جلب السعر: {type(exc).__name__}")


async def watch_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not authorized(update):
        return
    with db() as conn:
        conn.execute(
            "INSERT INTO subscribers(chat_id, enabled) VALUES (?, 1) "
            "ON CONFLICT(chat_id) DO UPDATE SET enabled=1",
            (update.effective_chat.id,),
        )
    await update.message.reply_text("تم تفعيل تنبيهات التحليل كل دقيقة تقريباً.")


async def stop_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not authorized(update):
        return
    with db() as conn:
        conn.execute("UPDATE subscribers SET enabled=0 WHERE chat_id=?", (update.effective_chat.id,))
    await update.message.reply_text("تم إيقاف التنبيهات. يمكنك تفعيلها مجدداً بالأمر /watch.")


async def alert_loop(application: Application):
    last_alert = {}
    while True:
        try:
            with db() as conn:
                subscribers = conn.execute(
                    "SELECT chat_id FROM subscribers WHERE enabled=1"
                ).fetchall()
            # Keep scanning even when nobody has enabled Telegram alerts.
            snapshot = await market_snapshot()
            # Alert only when at least two timeframes agree on a strong directional bias.
            frames = list(snapshot["frames"].values())
            bullish = sum(item["score"] >= 75 for item in frames)
            bearish = sum(item["score"] <= 25 for item in frames)
            direction = "bullish" if bullish >= 2 else "bearish" if bearish >= 2 else "neutral"
            if direction != "neutral" and direction != last_alert.get("direction"):
                message = format_report(snapshot)
                for (chat_id,) in subscribers:
                    try:
                        await application.bot.send_message(chat_id=chat_id, text=message)
                    except Exception:
                        log.exception("Could not send alert to chat %s", chat_id)
                last_alert["direction"] = direction
            elif direction == "neutral":
                last_alert["direction"] = "neutral"
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Background analysis cycle failed")
        await asyncio.sleep(INTERVAL)


def bridge_authorized(request):
    supplied = request.headers.get("X-Bridge-Key", "")
    return bool(BRIDGE_SECRET) and hmac.compare_digest(supplied, BRIDGE_SECRET)


async def mt5_command(request):
    if not bridge_authorized(request):
        raise web.HTTPUnauthorized()
    with db() as conn:
        row = conn.execute("SELECT state, updated_at FROM bridge_command WHERE id=1").fetchone()
    return web.json_response({"state": row[0] if row else "STOP", "updated_at": row[1] if row else None})


async def mt5_status(request):
    if not bridge_authorized(request):
        raise web.HTTPUnauthorized()
    try:
        payload = await request.json()
        if not isinstance(payload, dict):
            raise ValueError("status must be an object")
        allowed = {"server", "account_mode", "balance", "equity", "positions",
                   "trading_armed", "last_status", "binance_price", "binance_age",
                   "signal", "symbol", "closed_pnl"}
        clean = {key: payload.get(key) for key in allowed if key in payload}
        with db() as conn:
            conn.execute(
                "INSERT INTO mt5_status(id, payload, updated_at) VALUES (1, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET payload=excluded.payload, updated_at=excluded.updated_at",
                (json.dumps(clean), datetime.now(timezone.utc).isoformat())
            )
        return web.json_response({"ok": True})
    except (ValueError, TypeError):
        return web.json_response({"error": "Invalid status payload"}, status=400)


async def dashboard(request):
    return web.FileResponse("dashboard.html")


async def api_snapshot(request):
    try:
        snapshot = await market_snapshot()
        return web.json_response(snapshot)
    except Exception as exc:
        log.exception("Dashboard snapshot failed")
        return web.json_response({"error": type(exc).__name__}, status=503)


async def api_candles(request):
    timeframe = request.query.get("interval", "5m")
    if timeframe not in {"1m", "5m", "15m", "1h", "4h"}:
        return web.json_response({"error": "Unsupported interval"}, status=400)
    try:
        limit = min(500, max(50, int(request.query.get("limit", "200"))))
        async with httpx.AsyncClient(timeout=12) as client:
            candles = await get_klines(client, timeframe, limit)
        return web.json_response([
            {"time": int(c[0] / 1000), "open": float(c[1]), "high": float(c[2]),
             "low": float(c[3]), "close": float(c[4]), "volume": float(c[5])}
            for c in candles
        ])
    except Exception as exc:
        log.exception("Dashboard candles failed")
        return web.json_response({"error": type(exc).__name__}, status=503)


async def telegram_webhook(request):
    expected = hashlib.sha256((TOKEN + ":btc-ai-trader-webhook").encode()).hexdigest()[:40]
    supplied = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
    if not hmac.compare_digest(supplied, expected):
        raise web.HTTPUnauthorized()
    try:
        payload = await request.json()
        application = request.app["telegram_application"]
        update = Update.de_json(payload, application.bot)
        await application.process_update(update)
    except Exception:
        log.exception("Telegram webhook update failed")
        raise web.HTTPBadRequest()
    return web.json_response({"ok": True})


async def health(request):
    return web.json_response({
        "status": "ok",
        "service": "BTC AI Trader",
        "mode": "analysis_plus_demo_mt5_bridge" if BRIDGE_SECRET else "analysis_only",
        "mt5_bridge_configured": bool(BRIDGE_SECRET),
        "symbol": SYMBOL,
        "dashboard": "/",
        "market_stream": "Binance public WebSocket in browser",
    })


async def main():
    if not TOKEN:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is missing. Add it as a secret environment variable.")
    db()
    application = Application.builder().token(TOKEN).build()
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("myid", myid_command))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("analyze", analyze_command))
    application.add_handler(CommandHandler("price", price_command))
    application.add_handler(CommandHandler("dashboard", dashboard_command))
    application.add_handler(CommandHandler("watch", watch_command))
    application.add_handler(CommandHandler("stop", stop_command))
    application.add_handler(CallbackQueryHandler(control_callback, pattern=r"^control:(START|STOP|STATUS|REPORT)$"))

    await application.initialize()
    await application.start()
    app = web.Application()
    app["telegram_application"] = application
    app.router.add_get("/", dashboard)
    app.router.add_get("/api/snapshot", api_snapshot)
    app.router.add_get("/api/candles", api_candles)
    app.router.add_get("/health", health)
    app.router.add_post("/telegram/webhook", telegram_webhook)
    app.router.add_get("/api/mt5/command", mt5_command)
    app.router.add_post("/api/mt5/status", mt5_status)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", int(os.getenv("PORT", "10000")))
    await site.start()

    public_url = os.getenv("RENDER_EXTERNAL_URL", os.getenv("DASHBOARD_URL", "https://btc-ai-trader-ad42.onrender.com")).rstrip("/")
    webhook_secret = hashlib.sha256((TOKEN + ":btc-ai-trader-webhook").encode()).hexdigest()[:40]
    await application.bot.set_webhook(
        url=public_url + "/telegram/webhook",
        secret_token=webhook_secret,
        allowed_updates=Update.ALL_TYPES,
        drop_pending_updates=True,
    )
    log.info("Telegram webhook configured at %s/telegram/webhook", public_url)
    log.info("BTC AI Trader started; analysis interval=%ss", INTERVAL)
    try:
        await alert_loop(application)
    finally:
        await application.stop()
        await application.shutdown()
        await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
