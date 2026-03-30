"""
Telegram bot: /stopall kill switch, optional callback placeholders for alert-only mode.
"""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Optional

from telegram import Update
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes

from app.config import get_settings
from app.database import async_session_factory
from app.models import AppRuntimeFlags
from app import runtime as app_runtime
from sqlalchemy import select

if TYPE_CHECKING:
    pass

logger = logging.getLogger(__name__)

_stop_event: Optional[asyncio.Event] = None


async def cmd_stopall(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    async with async_session_factory() as session:
        r = await session.execute(select(AppRuntimeFlags).where(AppRuntimeFlags.id == 1))
        row = r.scalar_one_or_none()
        if row:
            row.kill_switch = True
            await session.commit()
    await app_runtime.sync_flags_to_cache()
    if update.message:
        await update.message.reply_text("Kill switch ON — all auto trading halted.")
    await app_runtime.log_dashboard("ERROR", "Kill switch activated via Telegram /stopall")


async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    if not q:
        return
    data = q.data or ""
    await q.answer()
    if data.startswith("skip_"):
        await q.edit_message_reply_markup(reply_markup=None)
    elif data.startswith("noop_"):
        await q.message.reply_text("Dashboard controls are authoritative — see web UI for real execution.")


async def _telegram_loop(stop: asyncio.Event) -> None:
    settings = get_settings()
    if not settings.telegram_bot_token:
        logger.warning("TELEGRAM_BOT_TOKEN not set — Telegram disabled")
        return

    application = (
        Application.builder()
        .token(settings.telegram_bot_token)
        .build()
    )
    application.add_handler(CommandHandler("stopall", cmd_stopall))
    application.add_handler(CallbackQueryHandler(on_callback))

    app_runtime.set_telegram_bot(application.bot)

    async with application:
        await application.initialize()
        await application.start()
        await application.updater.start_polling(allowed_updates=Update.ALL_TYPES)
        logger.info("Telegram polling started")
        try:
            await stop.wait()
        finally:
            await application.updater.stop()
            await application.stop()
            await application.shutdown()


def start_telegram(stop: asyncio.Event) -> asyncio.Task:
    global _stop_event
    _stop_event = stop
    return asyncio.create_task(_telegram_loop(stop))
