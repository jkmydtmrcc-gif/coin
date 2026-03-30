"""
Smart exit + risk engine for both LIVE and PAPER positions.

Order of operations per tick (first hit wins early-return):
  1) Rug / microstructure emergencies (volume crash, holder dump snapshot)
  2) Birdeye / tape rug signals (rate-limited while holding)
  3) Hard stop
  4) Time-based weak pump exit (partial)
  5) Tiered take-profits
  6) Volume crash (remainder — belt & suspenders vs step 1)
  7) Price stall (no new structural high)
  8) Dynamic trailing stop from peak
"""

from __future__ import annotations

import logging
import math
import time
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.dexscreener import get_best_pair_metrics
from app.ids import is_paper_storage_mint, to_canonical_mint
from app.jupiter_swap import lamports_to_sol, swap_token_to_sol
from app.market_state import (
    record_market_sample,
    update_top10_snapshot,
    volume_dropped_severely,
)
from app.models import ClosedTrade, Position, PositionStatus
from app.paper_trading import simulate_exit_sol
from app.rpc_solana import get_top10_holders_pct
from app import runtime as app_runtime
from app.rug_detector import analyze_open_position

logger = logging.getLogger(__name__)

_open_rug_last: dict[str, float] = {}


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _now_ts() -> float:
    return time.time()


def _pct_change(entry: float, now: float) -> float:
    if entry <= 0:
        return 0.0
    return ((now - entry) / entry) * 100.0


def _day_key_from_dt(dt: datetime, tz_name: str) -> str:
    try:
        from zoneinfo import ZoneInfo

        z = ZoneInfo(tz_name)
        local = dt.replace(tzinfo=timezone.utc).astimezone(z)
        return local.strftime("%Y-%m-%d")
    except Exception:
        return dt.strftime("%Y-%m-%d")


async def _record_partial_close(
    session: AsyncSession,
    pos: Position,
    sell_raw: int,
    reason: str,
    exit_price: float,
    sol_received_lamports: int,
    entry_sol_part: float,
) -> float:
    """Persist closed-trade leg; returns realized SOL PnL for the slice."""
    settings = get_settings()
    if sell_raw <= 0:
        return 0.0

    total_raw = max(int(pos.token_amount_raw), 1)
    exit_sol = lamports_to_sol(sol_received_lamports)

    pnl_sol = exit_sol - entry_sol_part
    pnl_pct = _pct_change(entry_sol_part, exit_sol) if entry_sol_part > 0 else 0.0

    day_key = _day_key_from_dt(_now(), settings.summary_timezone)

    ct = ClosedTrade(
        position_id=pos.id,
        mint=to_canonical_mint(pos.mint),
        symbol=pos.symbol,
        entry_price_usd=pos.entry_price_usd,
        exit_price_usd=exit_price,
        entry_sol=entry_sol_part,
        exit_sol=exit_sol,
        pnl_sol=pnl_sol,
        pnl_pct=pnl_pct,
        closed_at=_now(),
        reason=reason,
        day_key=day_key,
        is_paper=bool(pos.is_paper),
        position_opened_at=pos.opened_at,
    )
    session.add(ct)

    new_raw = total_raw - sell_raw
    pos.token_amount_raw = str(max(new_raw, 0))
    initial = int((pos.meta or {}).get("initial_raw", pos.token_amount_raw))
    pos.sold_fraction = min(1.0, pos.sold_fraction + (sell_raw / max(initial, 1)))

    if new_raw <= 0:
        pos.status = PositionStatus.CLOSED.value

    await app_runtime.update_daily_pnl_from_close(session, pnl_sol)
    await session.flush()
    return pnl_sol


def _dynamic_trailing_pct(settings, pos: Position, vol_m5: float) -> float:
    """Higher active flow ⇒ tighter trail (toward trailing_drop_min_pct)."""
    meta = pos.meta or {}
    baseline = float(meta.get("baseline_vol5") or 0.0)
    if baseline <= 0:
        baseline = max(vol_m5, 1.0)
        meta["baseline_vol5"] = baseline
        pos.meta = meta
    ratio = vol_m5 / max(baseline, 1e-9)
    ratio = min(max(ratio, 0.15), 4.0)
    span = settings.trailing_drop_max_pct - settings.trailing_drop_min_pct
    # ratio 4.0 => min trail; ratio low => max trail
    return settings.trailing_drop_max_pct - (ratio / 4.0) * span


async def _maybe_open_rug(session: AsyncSession, pos: Position, canonical: str, price: float) -> bool:
    """Returns True if we emergency-flat the whole position."""
    settings = get_settings()
    tmono = _now_ts()
    last = _open_rug_last.get(canonical, 0.0)
    if tmono - last < settings.rug_recheck_open_position_sec:
        return False
    _open_rug_last[canonical] = tmono

    rv = await analyze_open_position(canonical, pos.creator_wallet, pos.opened_at)
    if rv.emergency_exit:
        await _execute_sell_all(session, pos.id, price, "rug_" + ",".join(rv.reasons)[:60])
        return True
    return False


async def evaluate_position(session: AsyncSession, pos: Position) -> None:
    settings = get_settings()
    if pos.status != PositionStatus.OPEN.value:
        return

    canonical = pos.meta.get("canonical_mint") if pos.meta else to_canonical_mint(pos.mint)
    if not canonical:
        canonical = to_canonical_mint(pos.mint)

    _, metrics = await get_best_pair_metrics(canonical)
    price = float(metrics.get("price_usd") or 0)
    vol_m5 = float(metrics.get("volume_5m_usd") or 0)
    if price <= 0:
        logger.debug("No price for %s — skip tick", canonical)
        return

    record_market_sample(canonical, vol_m5, price)

    entry = pos.entry_price_usd or price
    pnl_pct = _pct_change(entry, price)

    opened = pos.opened_at
    if opened.tzinfo is not None:
        opened = opened.replace(tzinfo=None)
    age_min = (_now() - opened).total_seconds() / 60.0

    total_raw = int(pos.token_amount_raw)
    if total_raw <= 0:
        pos.status = PositionStatus.CLOSED.value
        await session.commit()
        return

    pos.meta = pos.meta or {}
    if pos.meta.get("initial_raw"):
        initial_raw = int(pos.meta["initial_raw"])
    else:
        initial_raw = total_raw
        pos.meta["initial_raw"] = str(initial_raw)

    # --- holder snapshot dump (instant layer) ---
    top10 = await get_top10_holders_pct(canonical)
    dump_reason = update_top10_snapshot(canonical, top10)
    if dump_reason:
        await app_runtime.log_dashboard("WARN", f"{canonical[:8]}… holder signal {dump_reason}")
        await _execute_sell_all(session, pos.id, price, f"holder_dump_{dump_reason}")
        return

    # --- volume cliff ---
    if volume_dropped_severely(
        canonical,
        window_sec=settings.volume_crash_window_sec,
        drop_ratio=settings.volume_crash_drop_ratio,
    ):
        await _execute_sell_all(session, pos.id, price, "volume_cliff")
        return

    # --- open rug sweep (Birdeye / tape) ---
    if await _maybe_open_rug(session, pos, canonical, price):
        return

    # --- peak + structure clock ---
    if pos.peak_price_usd <= 0:
        pos.peak_price_usd = max(price, entry)
    else:
        pos.peak_price_usd = max(pos.peak_price_usd, price)

    if price >= pos.peak_price_usd * 0.999:
        pos.meta["last_structure_high_ts"] = _now_ts()

    await session.flush()

    # Hard stop
    if pnl_pct <= settings.hard_stop_loss_pct:
        await _execute_sell_all(session, pos.id, price, "hard_stop")
        return

    # Time exit partial
    if not pos.time_exit_done and age_min >= settings.time_exit_minutes and pnl_pct < settings.time_exit_min_pump_pct:
        sell_raw = int(math.floor(total_raw * settings.time_exit_sell_fraction))
        if sell_raw > 0:
            await _execute_sell_raw(session, pos.id, sell_raw, price, "time_exit_weak_pump")
        fresh = await session.get(Position, pos.id)
        if fresh:
            fresh.time_exit_done = True
            await session.commit()
        return

    # Tiers
    tier_frac_settings = [
        (200.0, settings.tier_sell_200_pct, "tier_200", "tier_200_done"),
        (500.0, settings.tier_sell_500_pct, "tier_500", "tier_500_done"),
        (1000.0, settings.tier_sell_1000_pct, "tier_1000", "tier_1000_done"),
    ]
    for threshold_pct, fraction, reason, attr in tier_frac_settings:
        live = await session.get(Position, pos.id)
        if not live or live.status != PositionStatus.OPEN.value:
            return
        if getattr(live, attr):
            continue
        total_raw = int(live.token_amount_raw)
        if total_raw <= 0:
            return
        if pnl_pct >= threshold_pct:
            sell_raw = int(math.floor(initial_raw * fraction))
            sell_raw = min(sell_raw, total_raw)
            if sell_raw > 0:
                ok = await _execute_sell_raw(session, live.id, sell_raw, price, reason)
                if ok:
                    mark = await session.get(Position, pos.id)
                    if mark:
                        setattr(mark, attr, True)
                        await session.commit()
            rem = await session.get(Position, pos.id)
            if not rem or rem.status != PositionStatus.OPEN.value:
                return

    cur = await session.get(Position, pos.id)
    if not cur or cur.status != PositionStatus.OPEN.value:
        return
    total_raw = int(cur.token_amount_raw)
    if total_raw <= 0:
        return

    # Price stall — no fresh structural high in N seconds => partial derisk
    last_hi = float(cur.meta.get("last_structure_high_ts") or 0)
    if last_hi > 0 and (_now_ts() - last_hi) >= settings.price_stall_no_new_high_sec and pnl_pct >= 3.0:
        sell_raw = int(math.floor(total_raw * settings.price_stall_partial_sell_fraction))
        if sell_raw > 0:
            await _execute_sell_raw(session, cur.id, sell_raw, price, "price_stall_partial")
            refreshed = await session.get(Position, cur.id)
            if refreshed and refreshed.status == PositionStatus.OPEN.value:
                refreshed.meta = refreshed.meta or {}
                refreshed.meta["last_structure_high_ts"] = _now_ts()
                await session.commit()
        return

    # Dynamic trailing
    trail_pct = _dynamic_trailing_pct(settings, cur, vol_m5)
    peak = cur.peak_price_usd or price
    trail_line = peak * (1.0 - trail_pct / 100.0)
    if price <= trail_line and peak >= entry * 1.2:
        await _execute_sell_all(session, cur.id, price, f"trail_{trail_pct:.1f}pct")
        return


async def _execute_sell_raw(
    session: AsyncSession,
    position_id: int,
    sell_raw: int,
    price: float,
    reason: str,
) -> bool:
    pos = await session.get(Position, position_id)
    if not pos:
        return True
    total_raw = int(pos.token_amount_raw)
    sell_raw = min(max(sell_raw, 0), total_raw)
    if sell_raw <= 0:
        return True

    closes_fully = sell_raw >= total_raw
    entry_part = pos.entry_sol * (sell_raw / max(total_raw, 1))
    canonical = pos.meta.get("canonical_mint") if pos.meta else to_canonical_mint(pos.mint)

    if pos.is_paper or is_paper_storage_mint(pos.mint):
        exit_sol = simulate_exit_sol(entry_part, pos.entry_price_usd or price, price)
        lamports = int(round(exit_sol * 1e9))
        realized = await _record_partial_close(session, pos, sell_raw, reason, price, lamports, entry_part)
        await session.commit()
        await app_runtime.log_dashboard("INFO", f"PAPER exit {pos.symbol} {reason} raw={sell_raw}")
        pct = _pct_change(pos.entry_price_usd or price, price)
        await app_runtime.notify_trade_closed(
            f"{'Closed' if closes_fully else 'Sell'}: {pos.symbol}", pct, realized, is_paper=True
        )
        return True

    res = await swap_token_to_sol(to_canonical_mint(pos.mint), str(sell_raw))
    if not res.ok:
        logger.error("Sell failed %s: %s", pos.mint, res.error)
        await app_runtime.log_dashboard("ERROR", f"Sell failed {pos.symbol}: {res.error}")
        return False

    lamports = int(res.out_amount_raw or 0)
    realized = await _record_partial_close(session, pos, sell_raw, reason, price, lamports, entry_part)
    await session.commit()
    await app_runtime.log_dashboard("INFO", f"LIVE exit {pos.symbol} {reason} raw={sell_raw}")
    pct = _pct_change(pos.entry_price_usd or price, price)
    await app_runtime.notify_trade_closed(
        f"{'Closed' if closes_fully else 'Sell'}: {pos.symbol}", pct, realized, is_paper=False
    )
    return True


async def _execute_sell_all(session: AsyncSession, position_id: int, price: float, reason: str) -> None:
    pos = await session.get(Position, position_id)
    if not pos:
        return
    total_raw = int(pos.token_amount_raw)
    if total_raw <= 0:
        pos.status = PositionStatus.CLOSED.value
        await session.commit()
        return
    await _execute_sell_raw(session, position_id, total_raw, price, reason)


async def tick_all_open_positions(session: AsyncSession) -> None:
    if app_runtime.get_cached_kill_switch():
        return

    result = await session.execute(select(Position).where(Position.status == PositionStatus.OPEN.value))
    rows = result.scalars().all()
    for pos in rows:
        try:
            await evaluate_position(session, pos)
        except Exception:
            logger.exception("evaluate_position failed for %s", pos.mint)
