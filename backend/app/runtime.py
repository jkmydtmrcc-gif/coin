"""
Process-wide runtime: dashboard WebSocket fan-out, cached flags, logging hooks, Telegram callbacks.
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Any, Optional, TYPE_CHECKING
from zoneinfo import ZoneInfo

from fastapi import WebSocket
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database import async_session_factory
from app.models import AppRuntimeFlags, DashboardLog

if TYPE_CHECKING:
    from telegram import Bot

logger = logging.getLogger(__name__)

_dashboard_clients: set[WebSocket] = set()
_client_lock = asyncio.Lock()

_cached_flags: dict[str, Any] = {
    "auto_mode": False,
    "alert_only_mode": True,
    "kill_switch": False,
    "paper_mode": True,
    "total_sol_wallet": 10.0,
    "risk_percent_per_trade": 5.0,
}

_telegram_bot: Optional[Any] = None


def set_telegram_bot(bot: Any) -> None:
    global _telegram_bot
    _telegram_bot = bot


def get_telegram_bot() -> Optional[Any]:
    return _telegram_bot


async def register_dashboard_ws(ws: WebSocket) -> None:
    await ws.accept()
    async with _client_lock:
        _dashboard_clients.add(ws)


async def unregister_dashboard_ws(ws: WebSocket) -> None:
    async with _client_lock:
        _dashboard_clients.discard(ws)


async def broadcast_json(payload: dict[str, Any]) -> None:
    dead: list[WebSocket] = []
    text = json.dumps(payload, default=str)
    async with _client_lock:
        clients = list(_dashboard_clients)
    for ws in clients:
        try:
            await ws.send_text(text)
        except Exception:
            dead.append(ws)
    async with _client_lock:
        for ws in dead:
            _dashboard_clients.discard(ws)


def get_cached_kill_switch() -> bool:
    return bool(_cached_flags.get("kill_switch"))


def get_cached_auto_mode() -> bool:
    return bool(_cached_flags.get("auto_mode"))


def get_cached_paper_mode() -> bool:
    return bool(_cached_flags.get("paper_mode", True))


async def refresh_flags_cache(session: AsyncSession) -> None:
    global _cached_flags
    r = await session.execute(select(AppRuntimeFlags).where(AppRuntimeFlags.id == 1))
    row = r.scalar_one_or_none()
    if not row:
        return
    _cached_flags = {
        "auto_mode": row.auto_mode,
        "alert_only_mode": row.alert_only_mode,
        "kill_switch": row.kill_switch,
        "paper_mode": bool(getattr(row, "paper_mode", True)),
        "total_sol_wallet": float(getattr(row, "total_sol_wallet", 10.0)),
        "max_sol_per_trade": row.max_sol_per_trade,
        "risk_percent_per_trade": float(getattr(row, "risk_percent_per_trade", 5.0)),
        "daily_loss_limit_sol": row.daily_loss_limit_sol,
        "daily_realized_pnl_sol": row.daily_realized_pnl_sol,
    }


async def sync_flags_to_cache() -> None:
    async with async_session_factory() as session:
        await refresh_flags_cache(session)


async def log_dashboard(level: str, message: str) -> None:
    async with async_session_factory() as session:
        session.add(DashboardLog(level=level, message=message, created_at=_utc_naive_now()))
        await session.commit()
    await broadcast_json({"type": "log", "level": level, "message": message, "at": _utc_naive_now().isoformat()})


def _utc_naive_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


async def update_daily_pnl_from_close(session: AsyncSession, pnl_sol: float) -> None:
    settings = get_settings()
    r = await session.execute(select(AppRuntimeFlags).where(AppRuntimeFlags.id == 1))
    row = r.scalar_one_or_none()
    if not row:
        return
    try:
        z = ZoneInfo(settings.summary_timezone)
        today = datetime.now(z).strftime("%Y-%m-%d")
        if row.daily_reset_utc_date != today:
            row.daily_realized_pnl_sol = 0.0
            row.daily_reset_utc_date = today
    except Exception:
        pass
    row.daily_realized_pnl_sol = float(row.daily_realized_pnl_sol or 0) + pnl_sol
    # Daily loss limit: negative PnL beyond threshold → kill
    if row.daily_realized_pnl_sol <= -abs(settings.daily_loss_limit_sol):
        row.kill_switch = True
        await log_dashboard("ERROR", f"Daily loss limit hit ({row.daily_realized_pnl_sol:.4f} SOL). Kill switch ON.")
    await session.flush()
    _cached_flags["kill_switch"] = row.kill_switch
    _cached_flags["daily_realized_pnl_sol"] = row.daily_realized_pnl_sol


async def notify_alert_only_buttons(mint: str, symbol: str, text: str) -> None:
    """Telegram alert with inline Buy / Skip when bot available."""
    if _telegram_bot is None:
        return
    settings = get_settings()
    chat = settings.telegram_chat_id
    if not chat:
        return
    try:
        from telegram import InlineKeyboardButton, InlineKeyboardMarkup

        kb = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("Buy mock (see README)", callback_data=f"noop_{mint[:8]}"),
                    InlineKeyboardButton("Skip", callback_data=f"skip_{mint[:8]}"),
                ]
            ]
        )
        await _telegram_bot.send_message(chat_id=chat, text=text, reply_markup=kb)
    except Exception:
        logger.exception("telegram notify failed")


async def notify_trade_closed(
    label: str,
    pnl_price_pct: float,
    realized_sol: float,
    *,
    is_paper: bool = False,
) -> None:
    if _telegram_bot is None:
        return
    settings = get_settings()
    chat = settings.telegram_chat_id
    if not chat:
        return
    prefix = "[PAPER] " if is_paper else ""
    msg = f"{prefix}{label} {pnl_price_pct:+.1f}% → Realized: {realized_sol:+.4f} SOL"
    try:
        await _telegram_bot.send_message(chat_id=chat, text=msg)
    except Exception:
        logger.exception("telegram trade closed failed")
