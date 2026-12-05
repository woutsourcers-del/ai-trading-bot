"""Trade alerts: Telegram (plain requests, optional) or console/file log.

Telegram needs TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in .env.
Only that chat ID gets alerts. Without them, alerts are logged only.

Video alert format:
Direction / Entry / SL / TP / Lot / Confidence / Timeframe / Reasoning / News summary.
"""
import logging
import os

import requests

log = logging.getLogger(__name__)


def format_alert(trade, confidence=None, timeframe="M15+Daily", reasoning="", news_summary=""):
    return (
        f"📄 PAPER TRADE (demo, no real money)\n"
        f"Direction: {trade['direction']}\n"
        f"Instrument: {trade['instrument']}\n"
        f"Entry: {trade['entry']}\n"
        f"SL: {trade['stop_loss']} | TP: {trade['take_profit']}\n"
        f"Lot/Size: {trade['size']}\n"
        f"Confidence: {confidence if confidence is not None else '—'}/100\n"
        f"Timeframe: {timeframe}\n"
        f"Reasoning: {reasoning}\n"
        f"News: {news_summary}"
    )


def send_alert(message, cfg=None):
    token = os.getenv("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "")
    log.info("[ALERT] %s", message.replace("\n", " | "))
    if not token or not chat_id:
        log.info("Telegram not configured — alert logged only (set TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID in .env).")
        return False
    try:
        resp = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": message}, timeout=15,
        )
        resp.raise_for_status()
        return True
    except Exception as exc:  # noqa: BLE001
        log.warning("Telegram alert failed: %s", exc)
        return False
