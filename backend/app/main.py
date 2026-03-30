"""
FastAPI entrypoint: REST + dashboard WebSocket + background services.
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from collections import defaultdict
from datetime import datetime, timedelta, timezone
import csv
import io
from typing import Any, List, Optional

from zoneinfo import ZoneInfo

from fastapi import FastAPI, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.smart_exit import tick_all_open_positions
from app.config import get_settings
from app.daily_summary import send_daily_summary, setup_scheduler, shutdown_scheduler
from app.database import init_db, async_session_factory
from app.dexscreener import get_best_pair_metrics
from app.models import AlertLog, AppRuntimeFlags, ClosedTrade, DashboardLog, Position, PositionStatus
from app.pump_monitor import start_pump_monitor
from app.ids import to_canonical_mint
from app.schemas import (
    AlertOut,
    ClosedTradeOut,
    DashboardState,
    LogLineOut,
    PositionOut,
    RuntimeFlagsUpdate,
    StatsBucket,
    StatsOut,
)
from app.telegram_bot import start_telegram
from app import runtime as app_runtime

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("memeguard")

_background_stop: asyncio.Event | None = None
_background_tasks: list[asyncio.Task] = []


async def _seed_runtime_flags() -> None:
    async with async_session_factory() as session:
        r = await session.execute(select(AppRuntimeFlags).where(AppRuntimeFlags.id == 1))
        if r.scalar_one_or_none() is None:
            session.add(
                AppRuntimeFlags(
                    id=1,
                    auto_mode=False,
                    alert_only_mode=True,
                    kill_switch=False,
                    paper_mode=True,
                    total_sol_wallet=get_settings().total_sol_wallet,
                    max_sol_per_trade=get_settings().max_sol_per_trade,
                    risk_percent_per_trade=get_settings().risk_percent_per_trade,
                    daily_loss_limit_sol=get_settings().daily_loss_limit_sol,
                    daily_realized_pnl_sol=0.0,
                )
            )
            await session.commit()
            logger.info("Seeded AppRuntimeFlags id=1")


async def _exit_worker_loop(stop: asyncio.Event) -> None:
    while not stop.is_set():
        try:
            async with async_session_factory() as session:
                await tick_all_open_positions(session)
        except Exception:
            logger.exception("exit_worker tick failed")
        try:
            await asyncio.wait_for(stop.wait(), timeout=8.0)
            break
        except asyncio.TimeoutError:
            continue


async def _exit_worker_loop_wrapper(stop: asyncio.Event) -> None:
    try:
        await _exit_worker_loop(stop)
    except asyncio.CancelledError:
        return


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _background_stop, _background_tasks
    settings = get_settings()
    await init_db()
    await _seed_runtime_flags()
    async with async_session_factory() as session:
        await app_runtime.refresh_flags_cache(session)

    _background_stop = asyncio.Event()
    stop = _background_stop
    _background_tasks = [
        start_pump_monitor(stop),
        start_telegram(stop),
        asyncio.create_task(_exit_worker_loop_wrapper(stop)),
    ]
    setup_scheduler()
    logger.info("MemeGuard backend started (pump WS + telegram + exit worker)")
    yield
    stop.set()
    shutdown_scheduler()
    for t in _background_tasks:
        t.cancel()
    await asyncio.gather(*_background_tasks, return_exceptions=True)
    logger.info("MemeGuard backend stopped")


app = FastAPI(title="MemeGuard Sniper Pro API", lifespan=lifespan)

settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
async def health():
    return {"status": "ok", "service": "memeguard-sniper-pro"}


def _stats_bucket(rows: list[ClosedTrade]) -> StatsBucket:
    if not rows:
        return StatsBucket(
            trades=0,
            wins=0,
            losses=0,
            win_rate_pct=0.0,
            avg_win_sol=0.0,
            avg_loss_sol=0.0,
            total_realized_pnl_sol=0.0,
            roi_pct=0.0,
        )
    wins = [t for t in rows if t.pnl_sol > 0]
    losses = [t for t in rows if t.pnl_sol <= 0]
    total_pnl = sum(t.pnl_sol for t in rows)
    deployed = sum(t.entry_sol for t in rows)
    return StatsBucket(
        trades=len(rows),
        wins=len(wins),
        losses=len(losses),
        win_rate_pct=(len(wins) / len(rows)) * 100.0,
        avg_win_sol=sum(t.pnl_sol for t in wins) / len(wins) if wins else 0.0,
        avg_loss_sol=sum(t.pnl_sol for t in losses) / len(losses) if losses else 0.0,
        total_realized_pnl_sol=round(total_pnl, 6),
        roi_pct=round((total_pnl / deployed) * 100.0, 4) if deployed > 0 else 0.0,
    )


def _compute_trade_size(total_sol_wallet: float, max_sol_per_trade: float, risk_percent_per_trade: float) -> float:
    return max(0.0, min(max_sol_per_trade, total_sol_wallet * (risk_percent_per_trade / 100.0)))


@app.get("/api/state", response_model=DashboardState)
async def get_state():
    async with async_session_factory() as session:
        r = await session.execute(select(AppRuntimeFlags).where(AppRuntimeFlags.id == 1))
        row = r.scalar_one_or_none()
        paper_mode = bool(getattr(row, "paper_mode", True)) if row else True
        c = await session.execute(
            select(Position).where(
                Position.status == PositionStatus.OPEN.value,
                Position.is_paper == paper_mode,
            )
        )
        open_n = len(c.scalars().all())
    st = get_settings()
    if not row:
        return DashboardState(
            auto_mode=False,
            alert_only_mode=True,
            kill_switch=False,
            paper_mode=True,
            total_sol_wallet=st.total_sol_wallet,
            max_sol_per_trade=st.max_sol_per_trade,
            risk_percent_per_trade=st.risk_percent_per_trade,
            computed_trade_size_sol=_compute_trade_size(st.total_sol_wallet, st.max_sol_per_trade, st.risk_percent_per_trade),
            daily_loss_limit_sol=st.daily_loss_limit_sol,
            daily_realized_pnl_sol=0.0,
            open_positions=open_n,
            dry_run_swaps=st.dry_run_swaps,
        )
    total_sol_wallet = float(getattr(row, "total_sol_wallet", st.total_sol_wallet))
    max_sol_per_trade = float(row.max_sol_per_trade)
    risk_percent_per_trade = float(getattr(row, "risk_percent_per_trade", st.risk_percent_per_trade))
    return DashboardState(
        auto_mode=row.auto_mode,
        alert_only_mode=row.alert_only_mode,
        kill_switch=row.kill_switch,
        paper_mode=bool(getattr(row, "paper_mode", True)),
        total_sol_wallet=total_sol_wallet,
        max_sol_per_trade=max_sol_per_trade,
        risk_percent_per_trade=risk_percent_per_trade,
        computed_trade_size_sol=_compute_trade_size(total_sol_wallet, max_sol_per_trade, risk_percent_per_trade),
        daily_loss_limit_sol=row.daily_loss_limit_sol,
        daily_realized_pnl_sol=row.daily_realized_pnl_sol,
        open_positions=open_n,
        dry_run_swaps=st.dry_run_swaps,
    )


@app.patch("/api/state")
async def patch_state(body: RuntimeFlagsUpdate):
    async with async_session_factory() as session:
        r = await session.execute(select(AppRuntimeFlags).where(AppRuntimeFlags.id == 1))
        row = r.scalar_one_or_none()
        if not row:
            return {"ok": False}
        if body.auto_mode is not None:
            row.auto_mode = body.auto_mode
        if body.alert_only_mode is not None:
            row.alert_only_mode = body.alert_only_mode
        if body.kill_switch is not None:
            row.kill_switch = body.kill_switch
        if body.total_sol_wallet is not None:
            row.total_sol_wallet = body.total_sol_wallet
        if body.max_sol_per_trade is not None:
            row.max_sol_per_trade = body.max_sol_per_trade
        if body.risk_percent_per_trade is not None:
            row.risk_percent_per_trade = body.risk_percent_per_trade
        if body.daily_loss_limit_sol is not None:
            row.daily_loss_limit_sol = body.daily_loss_limit_sol
        if body.paper_mode is not None:
            row.paper_mode = body.paper_mode

        # Enforce mutual exclusivity for main mode toggle
        if row.auto_mode:
            row.alert_only_mode = False
        else:
            row.alert_only_mode = True

        await session.commit()
    await app_runtime.sync_flags_to_cache()
    await app_runtime.broadcast_json({"type": "state_patch", "data": body.model_dump(exclude_none=True)})
    return {"ok": True}


@app.post("/api/kill_switch")
async def post_kill_switch():
    async with async_session_factory() as session:
        r = await session.execute(select(AppRuntimeFlags).where(AppRuntimeFlags.id == 1))
        row = r.scalar_one()
        row.kill_switch = True
        await session.commit()
    await app_runtime.sync_flags_to_cache()
    await app_runtime.log_dashboard("ERROR", "Kill switch ON (dashboard)")
    return {"ok": True}


@app.post("/api/test_daily_summary")
async def test_daily_summary():
    """Dev helper — triggers Telegram daily summary immediately."""
    await send_daily_summary()
    return {"ok": True}


@app.get("/api/alerts", response_model=List[AlertOut])
async def list_alerts(limit: int = 100):
    async with async_session_factory() as session:
        r = await session.execute(select(AlertLog).order_by(AlertLog.created_at.desc()).limit(limit))
        rows = r.scalars().all()
    return [
        AlertOut(
            id=x.id,
            mint=x.mint,
            symbol=x.symbol,
            message=x.message,
            created_at=x.created_at,
            payload=x.payload,
        )
        for x in rows
    ]


@app.get("/api/logs", response_model=List[LogLineOut])
async def list_logs(limit: int = 200, level: Optional[str] = None):
    async with async_session_factory() as session:
        q = select(DashboardLog)
        if level:
            q = q.where(DashboardLog.level == level.upper())
        q = q.order_by(DashboardLog.created_at.desc()).limit(limit)
        r = await session.execute(q)
        rows = r.scalars().all()
    return [LogLineOut(id=x.id, level=x.level, message=x.message, created_at=x.created_at) for x in rows]


@app.get("/api/stats", response_model=StatsOut)
async def get_stats():
    async with async_session_factory() as session:
        r = await session.execute(select(ClosedTrade))
        rows = list(r.scalars().all())
    paper = [t for t in rows if getattr(t, "is_paper", False)]
    live = [t for t in rows if not getattr(t, "is_paper", False)]
    return StatsOut(paper=_stats_bucket(paper), live=_stats_bucket(live), all=_stats_bucket(rows))


@app.get("/api/positions", response_model=List[PositionOut])
async def list_positions(
    mode: str = Query("current", description="current | paper | live | all"),
):
    """
    `current` — only rows matching the dashboard Paper/Live toggle (active book).
    """
    async with async_session_factory() as session:
        fl = await session.execute(select(AppRuntimeFlags).where(AppRuntimeFlags.id == 1))
        flags = fl.scalar_one_or_none()
        pm = bool(getattr(flags, "paper_mode", True)) if flags else True
        q = select(Position).where(Position.status == PositionStatus.OPEN.value)
        if mode == "current":
            q = q.where(Position.is_paper == pm)
        elif mode == "paper":
            q = q.where(Position.is_paper.is_(True))
        elif mode == "live":
            q = q.where(Position.is_paper.is_(False))
        r = await session.execute(q)
        rows = r.scalars().all()
    out: list[PositionOut] = []
    for p in rows:
        canon = to_canonical_mint(p.mint)
        _, m = await get_best_pair_metrics(canon)
        cur = float(m.get("price_usd") or 0)
        entry = p.entry_price_usd or cur or 1e-9
        u_pct = ((cur - entry) / entry) * 100.0 if entry > 0 else 0.0
        u_sol = (p.entry_sol * (cur / entry) - p.entry_sol) if entry > 0 else 0.0
        out.append(
            PositionOut(
                id=p.id,
                mint=canon,
                symbol=p.symbol,
                name=p.name,
                entry_price_usd=p.entry_price_usd,
                entry_sol=p.entry_sol,
                opened_at=p.opened_at,
                status=p.status,
                peak_price_usd=p.peak_price_usd,
                sold_fraction=p.sold_fraction,
                is_paper=bool(getattr(p, "is_paper", False)),
                current_price_usd=cur,
                unrealized_pnl_sol=u_sol,
                unrealized_pct=u_pct,
            )
        )
    return out


@app.get("/api/trades", response_model=List[ClosedTradeOut])
async def list_trades(limit: int = 500):
    async with async_session_factory() as session:
        r = await session.execute(select(ClosedTrade).order_by(ClosedTrade.closed_at.desc()).limit(limit))
        rows = r.scalars().all()
    return [
        ClosedTradeOut(
            id=t.id,
            mint=t.mint,
            symbol=t.symbol,
            entry_price_usd=t.entry_price_usd,
            exit_price_usd=t.exit_price_usd,
            entry_sol=t.entry_sol,
            exit_sol=t.exit_sol,
            pnl_sol=t.pnl_sol,
            pnl_pct=t.pnl_pct,
            closed_at=t.closed_at,
            reason=t.reason,
            day_key=t.day_key,
            is_paper=bool(getattr(t, "is_paper", False)),
            position_opened_at=getattr(t, "position_opened_at", None),
        )
        for t in rows
    ]


def _chart_bucket_rows(rows: list[ClosedTrade], paper: Optional[bool]) -> list[ClosedTrade]:
    if paper is None:
        return rows
    return [t for t in rows if bool(getattr(t, "is_paper", False)) == paper]


@app.get("/api/pnl_chart")
async def pnl_chart(
    days: int = 30,
    mode: str = Query("both", description="paper | live | both"),
):
    """Cumulative realized PnL per calendar day — optionally split simulated vs wallet."""
    st = get_settings()
    async with async_session_factory() as session:
        r = await session.execute(select(ClosedTrade))
        rows = list(r.scalars().all())

    z = ZoneInfo(st.summary_timezone)
    today = datetime.now(z).date()

    def build_series(subset: list[ClosedTrade]) -> tuple[list[dict[str, Any]], float]:
        by_day: defaultdict[str, float] = defaultdict(float)
        for t in subset:
            by_day[t.day_key] += t.pnl_sol
        series: list[dict[str, Any]] = []
        cum = 0.0
        for i in range(days - 1, -1, -1):
            d = today - timedelta(days=i)
            k = d.strftime("%Y-%m-%d")
            day_pnl = float(by_day.get(k, 0.0))
            cum += day_pnl
            series.append({"day": k, "dayPnl": round(day_pnl, 6), "cumulative": round(cum, 6)})
        return series, cum

    if mode == "paper":
        s, c = build_series(_chart_bucket_rows(rows, True))
        return {"series": s, "cumulative_total": round(c, 6), "mode": "paper"}
    if mode == "live":
        s, c = build_series(_chart_bucket_rows(rows, False))
        return {"series": s, "cumulative_total": round(c, 6), "mode": "live"}
    sp, cp = build_series(_chart_bucket_rows(rows, True))
    sl, cl = build_series(_chart_bucket_rows(rows, False))
    sb, cb = build_series(rows)
    return {
        "series": sb,
        "cumulative_total": round(cb, 6),
        "paper": {"series": sp, "cumulative_total": round(cp, 6)},
        "live": {"series": sl, "cumulative_total": round(cl, 6)},
        "mode": "both",
    }


@app.get("/api/export/trades.csv")
async def export_trades_csv(scope: str = Query("all", description="all | paper | live")):
    """Closed trades CSV for spreadsheet analysis."""
    async with async_session_factory() as session:
        r = await session.execute(select(ClosedTrade).order_by(ClosedTrade.closed_at.desc()))
        rows = list(r.scalars().all())
    if scope == "paper":
        rows = [t for t in rows if getattr(t, "is_paper", False)]
    elif scope == "live":
        rows = [t for t in rows if not getattr(t, "is_paper", False)]

    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(
        [
            "is_paper",
            "symbol",
            "mint",
            "opened_at",
            "closed_at",
            "entry_sol",
            "exit_sol",
            "pnl_sol",
            "pnl_pct",
            "entry_price_usd",
            "exit_price_usd",
            "reason",
            "day_key",
        ]
    )
    for t in rows:
        po = getattr(t, "position_opened_at", None)
        w.writerow(
            [
                getattr(t, "is_paper", False),
                t.symbol,
                t.mint,
                po.isoformat() if po else "",
                t.closed_at.isoformat() if t.closed_at else "",
                t.entry_sol,
                t.exit_sol,
                t.pnl_sol,
                t.pnl_pct,
                t.entry_price_usd,
                t.exit_price_usd,
                t.reason,
                t.day_key,
            ]
        )
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="memeguard_trades.csv"'},
    )


@app.websocket("/ws/dashboard")
async def ws_dashboard(ws: WebSocket):
    await app_runtime.register_dashboard_ws(ws)
    try:
        st = await get_state()
        await ws.send_json({"type": "hello", "state": st.model_dump()})
        while True:
            # Client may send ping / state refresh requests
            msg = await ws.receive_text()
            if msg == "ping":
                await ws.send_json({"type": "pong"})
    except WebSocketDisconnect:
        pass
    finally:
        await app_runtime.unregister_dashboard_ws(ws)


if __name__ == "__main__":
    import uvicorn

    s = get_settings()
    uvicorn.run("app.main:app", host=s.api_host, port=s.api_port, reload=False)
