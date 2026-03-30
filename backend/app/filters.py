"""
Advanced meme filters — DexScreener + Solana RPC + optional Birdeye whale.

Pipeline order (see `pump_monitor.handle_new_token_event`):
  1) MemeGuard filters (this module) — liquidity, pump, volume, holder/dev caps, whale heuristic
  2) `rug_detector.analyze_pre_entry` — tape/LP/honeypot spikes *after* numeric gates pass

Keeping the split avoids duplicating RPC/Birdeye calls inside every filter tick while still allowing
fast numeric rejects on Dex data alone.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Optional

from app.birdeye import fetch_holders_count
from app.config import get_settings
from app.dexscreener import get_best_pair_metrics
from app.rpc_solana import get_creator_holdings_pct, get_top10_holders_pct
from app.whale_checker import WhaleSignal, detect_early_whale

logger = logging.getLogger(__name__)


@dataclass
class FilterResult:
    ok: bool
    reasons: list[str] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)


async def run_all_filters(
    mint: str,
    creator_wallet: Optional[str],
    token_creation_ts: Optional[float],
    launch_data: Optional[dict[str, Any]] = None,
) -> FilterResult:
    settings = get_settings()
    reasons: list[str] = []
    metrics: dict[str, Any] = {}

    pair, m = await get_best_pair_metrics(mint)
    metrics["dex"] = m
    if not pair:
        return FilterResult(False, ["no_dex_pair"], metrics)

    liq = m.get("liquidity_usd", 0)
    vol5 = m.get("volume_5m_usd", 0)
    ch5 = m.get("price_change_5m_pct", 0)
    ch15 = m.get("price_change_15m_pct", 0)

    if liq < settings.min_liquidity_usd:
        reasons.append(f"liquidity_low({liq:.0f}<{settings.min_liquidity_usd})")

    if vol5 < settings.min_volume_5m_usd:
        reasons.append(f"vol5_low({vol5:.0f}<{settings.min_volume_5m_usd})")

    pump_ok = ch5 >= settings.pump_5m_min_pct or ch15 >= settings.pump_15m_min_pct
    if not pump_ok:
        reasons.append(
            f"pump_weak(5m={ch5:.1f}% need>{settings.pump_5m_min_pct} or 15m={ch15:.1f}% need>{settings.pump_15m_min_pct})"
        )

    # PumpPortal often exposes a bonding curve progress-like field; accept multiple keys.
    bc = None
    if launch_data:
        for k in ("bondingCurveProgress", "bonding_curve_progress", "bondingProgress", "curveProgress"):
            if k in launch_data:
                try:
                    bc = float(launch_data[k])
                    if 0.0 <= bc <= 1.0:
                        bc *= 100.0
                    break
                except (TypeError, ValueError):
                    pass
    metrics["bonding_curve_progress_pct"] = bc
    if bc is not None and bc < settings.min_bonding_curve_progress_pct:
        reasons.append(f"bonding_curve_low({bc:.1f}<{settings.min_bonding_curve_progress_pct})")

    top10 = await get_top10_holders_pct(mint)
    metrics["top10_holders_pct"] = top10
    if top10 is None:
        if not settings.relax_holder_checks:
            reasons.append("top10_rpc_unknown")
    elif top10 > settings.max_top10_holders_pct:
        reasons.append(f"top10_high({top10:.1f}>{settings.max_top10_holders_pct})")

    dev_pct = await get_creator_holdings_pct(mint, creator_wallet)
    metrics["dev_wallet_pct"] = dev_pct
    if dev_pct is None:
        if not settings.relax_holder_checks:
            reasons.append("dev_wallet_unknown")
    elif dev_pct > settings.max_dev_wallet_pct:
        reasons.append(f"dev_wallet_high({dev_pct:.2f}>{settings.max_dev_wallet_pct})")

    holders = await fetch_holders_count(mint)
    metrics["holders_count"] = holders
    if holders is None:
        if not settings.relax_holder_checks:
            reasons.append("holders_unknown")
    elif holders < settings.min_holders_count:
        reasons.append(f"holders_low({holders}<{settings.min_holders_count})")

    whale: WhaleSignal = await detect_early_whale(mint, token_creation_ts)
    metrics["whale"] = {"detected": whale.detected, "detail": whale.detail}
    if whale.detail == "no_birdeye_key_strict_off" and settings.skip_whale_without_birdeye:
        metrics["whale"]["skipped"] = True
    elif not whale.detected:
        reasons.append(f"no_whale_signal({whale.detail})")

    ok = len(reasons) == 0
    if not ok:
        logger.info("Filter fail %s: %s", mint, "; ".join(reasons))
    return FilterResult(ok, reasons, metrics)
