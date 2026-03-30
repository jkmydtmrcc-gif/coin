"""
PumpPortal WebSocket client — new tokens, MemeGuard filters, rug layer, then PAPER or LIVE execution.
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Any, Optional

import websockets
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database import async_session_factory
from app.dexscreener import get_best_pair_metrics
from app.filters import run_all_filters
from app.ids import paper_storage_mint, to_canonical_mint
from app.jupiter_swap import swap_sol_to_token
from app.models import AlertLog, AppRuntimeFlags, Position, PositionStatus
from app.paper_trading import build_paper_position_row, persist_paper_open
from app import runtime as app_runtime
from app.rug_detector import analyze_pre_entry

logger = logging.getLogger(__name__)


def _utc_naive_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _compute_trade_size(total_sol_wallet: float, max_sol_per_trade: float, risk_percent_per_trade: float) -> float:
    return max(0.0, min(max_sol_per_trade, total_sol_wallet * (risk_percent_per_trade / 100.0)))


async def _count_open_positions(session: AsyncSession, is_paper: bool) -> int:
    r = await session.execute(
        select(func.count())
        .select_from(Position)
        .where(Position.status == PositionStatus.OPEN.value, Position.is_paper == is_paper)
    )
    return int(r.scalar() or 0)


async def _ensure_open_position(session: AsyncSession, canonical_mint: str, is_paper: bool) -> bool:
    if is_paper:
        mint_key = paper_storage_mint(canonical_mint)
    else:
        mint_key = canonical_mint
    r = await session.execute(
        select(Position).where(Position.mint == mint_key, Position.status == PositionStatus.OPEN.value)
    )
    return r.scalar_one_or_none() is not None


async def _open_live_position_after_buy(
    session: AsyncSession,
    mint: str,
    symbol: str,
    name: str,
    entry_price_usd: float,
    entry_sol: float,
    token_raw: str,
    creator_wallet: Optional[str],
) -> Position:
    pos = Position(
        mint=mint,
        symbol=symbol[:32],
        name=name[:128],
        entry_price_usd=entry_price_usd,
        entry_sol=entry_sol,
        token_amount_raw=str(token_raw),
        decimals=6,
        opened_at=_utc_naive_now(),
        status=PositionStatus.OPEN.value,
        peak_price_usd=entry_price_usd,
        creator_wallet=creator_wallet,
        is_paper=False,
        meta={"initial_raw": str(token_raw), "canonical_mint": mint},
    )
    session.add(pos)
    await session.commit()
    await session.refresh(pos)
    return pos


async def handle_new_token_event(payload: Any) -> None:
    if isinstance(payload, list) and payload:
        payload = payload[0]
    if not isinstance(payload, dict):
        return
    settings = get_settings()
    mint = (
        payload.get("mint")
        or payload.get("token")
        or payload.get("tokenMint")
        or (payload.get("data") or {}).get("mint")
    )
    if not mint:
        logger.debug("Skipping new token event without mint: %s", payload)
        return

    canonical = str(mint)
    symbol = str(payload.get("symbol") or payload.get("ticker") or "?")[:32]
    name = str(payload.get("name") or symbol)[:128]
    creator = payload.get("creator") or payload.get("creator_wallet") or payload.get("traderPublicKey")
    ts = payload.get("timestamp") or payload.get("blockTime")

    try:
        token_creation_ts = float(ts) if ts is not None else None
    except (TypeError, ValueError):
        token_creation_ts = None

    await asyncio.sleep(2.5)

    fr = await run_all_filters(
        canonical,
        str(creator) if creator else None,
        token_creation_ts,
        launch_data=payload,
    )
    if not fr.ok:
        await app_runtime.broadcast_json(
            {
                "type": "filter_reject",
                "mint": canonical,
                "symbol": symbol,
                "reasons": fr.reasons,
            }
        )
        return

    rv = await analyze_pre_entry(
        canonical,
        str(creator) if creator else None,
        token_creation_ts,
        pair_hint=None,
        metrics_hint=fr.metrics.get("dex"),
    )
    if rv.skip_entry:
        await app_runtime.log_dashboard(
            "WARN",
            f"Rug layer skip {symbol}: {', '.join(rv.reasons)}",
        )
        await app_runtime.broadcast_json(
            {
                "type": "rug_reject",
                "mint": canonical,
                "symbol": symbol,
                "reasons": rv.reasons,
            }
        )
        return

    # Load runtime flags before logging alert so payload can include simulation sizing hints.
    async with async_session_factory() as session:
        r = await session.execute(select(AppRuntimeFlags).where(AppRuntimeFlags.id == 1))
        flags = r.scalar_one_or_none()
        alert_only = flags.alert_only_mode if flags else True
        total_wallet = float(getattr(flags, "total_sol_wallet", settings.total_sol_wallet)) if flags else settings.total_sol_wallet
        max_sol = float(flags.max_sol_per_trade) if flags else settings.max_sol_per_trade
        risk_pct = float(getattr(flags, "risk_percent_per_trade", settings.risk_percent_per_trade)) if flags else settings.risk_percent_per_trade
        trade_size = _compute_trade_size(total_wallet, max_sol, risk_pct)
        paper_mode = bool(getattr(flags, "paper_mode", True)) if flags else True
    auto = app_runtime.get_cached_auto_mode()
    killed = app_runtime.get_cached_kill_switch()

    msg = (
        f"✅ *MemeGuard*\n`${symbol}` ({name})\n`{canonical}`\n"
        f"Liq ${fr.metrics.get('dex', {}).get('liquidity_usd', 0):.0f} | "
        f"5m vol ${fr.metrics.get('dex', {}).get('volume_5m_usd', 0):.0f}\n"
        f"5m {fr.metrics.get('dex', {}).get('price_change_5m_pct', 0):.1f}%"
    )

    async with async_session_factory() as session:
        session.add(
            AlertLog(
                mint=canonical,
                symbol=symbol,
                message=msg,
                payload={
                    "metrics": fr.metrics,
                    "reasons": fr.reasons,
                    "rug_meta": rv.meta,
                    "simulation": {
                        "paper_mode": paper_mode,
                        "alert_only": alert_only,
                        "simulated_entry_sol": trade_size,
                        "would_have_earned_sol": None,
                    },
                },
                created_at=_utc_naive_now(),
            )
        )
        await session.commit()

    await app_runtime.log_dashboard("INFO", f"Alert passed filters+risk: {symbol} ({canonical})")

    async with async_session_factory() as session:
        await app_runtime.refresh_flags_cache(session)

    await app_runtime.broadcast_json(
        {
            "type": "alert",
            "mint": canonical,
            "symbol": symbol,
            "message": msg,
            "metrics": fr.metrics,
        }
    )

    if trade_size <= 0:
        await app_runtime.log_dashboard("WARN", f"Computed trade size is zero for {symbol} — skipping")
        return

    # In PAPER mode we always simulate qualified signals (even Alert Only).
    # In LIVE mode, entry requires Auto mode + !kill_switch + !alert_only.
    if (not paper_mode) and (alert_only or not auto or killed):
        await app_runtime.notify_alert_only_buttons(canonical, symbol, msg.replace("*", ""))
        return
    if paper_mode and killed:
        return

    async with async_session_factory() as session:
        if await _count_open_positions(session, paper_mode) >= settings.max_open_positions:
            await app_runtime.log_dashboard("WARN", "Max open positions — skip entry")
            return
        if await _ensure_open_position(session, canonical, paper_mode):
            return

    buy_sol = trade_size
    _, metrics = await get_best_pair_metrics(canonical)
    entry_px = float(metrics.get("price_usd") or 0)

    if paper_mode:
        pos = build_paper_position_row(
            canonical_mint=canonical,
            symbol=symbol,
            name=name,
            entry_price_usd=entry_px,
            entry_sol=buy_sol,
            creator_wallet=str(creator) if creator else None,
        )
        async with async_session_factory() as session:
            pos = await persist_paper_open(session, pos)
        await app_runtime.log_dashboard(
            "INFO",
            f"PAPER OPEN {symbol} simulated {buy_sol} SOL @ ${entry_px:.8f}",
        )
        await app_runtime.notify_alert_only_buttons(
            canonical,
            symbol,
            f"{msg.replace('*', '')}\n[PAPER simulated] size={buy_sol:.4f} SOL",
        )
        await app_runtime.broadcast_json(
            {
                "type": "position_open",
                "paper": True,
                "position": {
                    "id": pos.id,
                    "mint": to_canonical_mint(pos.mint),
                    "symbol": pos.symbol,
                    "entry_sol": pos.entry_sol,
                    "entry_price_usd": pos.entry_price_usd,
                },
            }
        )
        return

    # LIVE wallet mode — Jupiter swap (respect DRY_RUN_SWAPS inside jupiter_swap)
    res = await swap_sol_to_token(str(canonical), buy_sol)
    if not res.ok:
        await app_runtime.log_dashboard("ERROR", f"LIVE buy failed {symbol}: {res.error}")
        return

    async with async_session_factory() as session:
        pos = await _open_live_position_after_buy(
            session,
            mint=str(canonical),
            symbol=symbol,
            name=name,
            entry_price_usd=entry_px,
            entry_sol=buy_sol,
            token_raw=str(res.out_amount_raw),
            creator_wallet=str(creator) if creator else None,
        )
        await app_runtime.log_dashboard("INFO", f"LIVE OPEN {symbol} spent {buy_sol} SOL tx={res.tx_signature}")
        await app_runtime.broadcast_json(
            {
                "type": "position_open",
                "paper": False,
                "position": {
                    "id": pos.id,
                    "mint": pos.mint,
                    "symbol": pos.symbol,
                    "entry_sol": pos.entry_sol,
                    "entry_price_usd": pos.entry_price_usd,
                },
            }
        )


async def _pump_ws_loop(stop_event: asyncio.Event) -> None:
    settings = get_settings()
    uri = settings.pumpportal_ws_url
    while not stop_event.is_set():
        try:
            async with websockets.connect(uri, ping_interval=20, ping_timeout=20) as ws:
                await ws.send(json.dumps({"method": "subscribeNewToken"}))
                await app_runtime.log_dashboard("INFO", "PumpPortal WebSocket connected")
                while not stop_event.is_set():
                    try:
                        raw = await asyncio.wait_for(ws.recv(), timeout=60.0)
                    except asyncio.TimeoutError:
                        await ws.ping()
                        continue
                    try:
                        data = json.loads(raw)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(data, dict) and data.get("errors"):
                        logger.warning("PumpPortal errors: %s", data["errors"])
                        continue
                    evt = data
                    if isinstance(data, dict) and isinstance(data.get("data"), dict):
                        inner = data["data"]
                        if any(k in inner for k in ("mint", "token", "tokenMint")):
                            evt = inner
                    if any(
                        isinstance(evt, dict) and k in evt for k in ("mint", "token", "tokenMint")
                    ) or (isinstance(evt, dict) and isinstance(evt.get("data"), dict) and "mint" in evt["data"]):
                        asyncio.create_task(handle_new_token_event(evt))
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.exception("PumpPortal WS error: %s", e)
            await app_runtime.log_dashboard("ERROR", f"PumpPortal WS reconnect in 5s: {e}")
            await asyncio.sleep(5)


def start_pump_monitor(stop_event: asyncio.Event) -> asyncio.Task:
    return asyncio.create_task(_pump_ws_loop(stop_event))
