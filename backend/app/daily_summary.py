"""
Daily 24h summary pushed to Telegram at 21:00 local timezone (configurable).
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import select

from app.config import get_settings
from app.database import async_session_factory
from app.models import ClosedTrade
from app import runtime as app_runtime

logger = logging.getLogger(__name__)

_scheduler: AsyncIOScheduler | None = None


def _bucket_lines(label: str, closed: list[ClosedTrade]) -> list[str]:
    if not closed:
        return [f"*{label}*: nema tradeova."]
    wins = [t for t in closed if t.pnl_sol > 0]
    losses = [t for t in closed if t.pnl_sol <= 0]
    total_pnl = sum(t.pnl_sol for t in closed)
    deployed = sum(t.entry_sol for t in closed)
    win_rate = (len(wins) / len(closed)) * 100.0
    roi = (total_pnl / deployed) * 100.0 if deployed > 0 else 0.0
    lines = [
        f"*{label}* — {len(closed)} trade(ova) | WR {win_rate:.1f}%",
        f"PnL: *{total_pnl:+.4f} SOL* | ROI na entry: *{roi:+.2f}%*",
        f"Avg win: {sum(t.pnl_sol for t in wins) / len(wins):+.4f} SOL" if wins else "Avg win: n/a",
        f"Avg loss: {sum(t.pnl_sol for t in losses) / len(losses):+.4f} SOL" if losses else "Avg loss: n/a",
    ]
    for t in sorted(closed, key=lambda x: x.closed_at):
        po = getattr(t, "position_opened_at", None)
        o = po.strftime("%H:%M") if po else "?"
        c = t.closed_at.strftime("%H:%M") if t.closed_at else "?"
        lines.append(
            f"• {'SIM' if getattr(t, 'is_paper', False) else 'LIVE'} {t.symbol} "
            f"in {o} → out {c} | {t.pnl_pct:+.1f}% | {t.pnl_sol:+.4f} SOL | {t.reason}"
        )
    return lines


def _format_detailed_report(label: str, closed: list[ClosedTrade]) -> str:
    if not closed:
        return f"📊 *MemeGuard 24h Report* — {label}\nNema zatvorenih tradeova."

    paper = [t for t in closed if getattr(t, "is_paper", False)]
    live = [t for t in closed if not getattr(t, "is_paper", False)]
    total_pnl = sum(t.pnl_sol for t in closed)
    deployed = sum(t.entry_sol for t in closed)
    roi_all = (total_pnl / deployed) * 100.0 if deployed > 0 else 0.0
    wins = [t for t in closed if t.pnl_sol > 0]
    win_rate = (len(wins) / len(closed)) * 100.0
    best = max(closed, key=lambda t: t.pnl_sol)
    worst = min(closed, key=lambda t: t.pnl_sol)

    header = [
        f"📊 *MemeGuard 24h Report* — {label}",
        f"Ukupno: *{total_pnl:+.4f} SOL* | ROI na entry: *{roi_all:+.2f}%* | WR: *{win_rate:.1f}%*",
        f"Broj tradeova: {len(closed)} (SIM {len(paper)} / LIVE {len(live)})",
        f"Best: {best.symbol} {best.pnl_pct:+.1f}% ({best.pnl_sol:+.4f} SOL)",
        f"Worst: {worst.symbol} {worst.pnl_pct:+.1f}% ({worst.pnl_sol:+.4f} SOL)",
        "",
    ]
    body: list[str] = []
    body.extend(_bucket_lines("SIMULACIJA (Paper)", paper))
    body.append("")
    body.extend(_bucket_lines("LIVE (novčanik)", live))
    return "\n".join(header + body)


async def send_daily_summary() -> None:
    settings = get_settings()
    bot = app_runtime.get_telegram_bot()
    if bot is None or not settings.telegram_chat_id:
        logger.info("Skip daily summary — Telegram not configured")
        return

    tz = ZoneInfo(settings.summary_timezone)
    now_local = datetime.now(tz)
    since_local = now_local - timedelta(hours=24)
    label = f"{since_local.strftime('%d.%m %H:%M')} - {now_local.strftime('%d.%m %H:%M')}"
    since_utc_naive = since_local.astimezone(ZoneInfo("UTC")).replace(tzinfo=None)

    async with async_session_factory() as session:
        closed = (
            (
                await session.execute(
                    select(ClosedTrade).where(ClosedTrade.closed_at >= since_utc_naive).order_by(ClosedTrade.closed_at)
                )
            )
            .scalars()
            .all()
        )

    text = _format_detailed_report(label, list(closed))
    try:
        await bot.send_message(chat_id=settings.telegram_chat_id, text=text, parse_mode="Markdown")
    except Exception:
        logger.exception("Daily summary send failed")
        try:
            await bot.send_message(chat_id=settings.telegram_chat_id, text=text)
        except Exception:
            logger.exception("Daily summary plain send failed")


def setup_scheduler() -> AsyncIOScheduler:
    global _scheduler
    settings = get_settings()
    sched = AsyncIOScheduler(timezone=settings.summary_timezone)
    sched.add_job(
        send_daily_summary,
        "cron",
        hour=settings.summary_hour,
        minute=settings.summary_minute,
        id="daily_summary",
        replace_existing=True,
    )
    sched.start()
    _scheduler = sched
    return sched


def shutdown_scheduler() -> None:
    global _scheduler
    if _scheduler:
        _scheduler.shutdown(wait=False)
        _scheduler = None
