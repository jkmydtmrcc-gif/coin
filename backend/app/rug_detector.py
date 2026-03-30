"""
Multi-layer rug / predatory behaviour heuristics — free data only (DexScreener + Birdeye + RPC).

Nothing here is a guarantee; false positives/negatives are expected. Comments explain each layer.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional

from app.birdeye import fetch_honeypot_hints, fetch_recent_trades, fetch_token_overview
from app.config import get_settings
from app.dexscreener import get_best_pair_metrics
from app.market_state import volume_spike_then_fade
from app.rpc_solana import get_top_holders_pct, get_wallet_token_balance_raw_ui

logger = logging.getLogger(__name__)


class RugSeverity:
    """How aggressively to react."""

    OK = "ok"
    WARN = "warn"
    CRITICAL = "critical"  # skip entry or emergency exit


@dataclass
class RugVerdict:
    severity: str = RugSeverity.OK
    skip_entry: bool = False
    emergency_exit: bool = False
    reasons: list[str] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)


def _pair_lp_unlock_days(pair: dict[str, Any]) -> Optional[float]:
    """
    Parse best-effort liquidity lock / unlock horizon from DexScreener pair JSON.
    Many Solana pairs omit this — returns None when unknown.
    """
    if not pair:
        return None
    for key in ("unlockDate", "unlockAt", "lpUnlock", "liquidityLockExpiry"):
        raw = pair.get(key)
        if raw is None and isinstance(pair.get("liquidity"), dict):
            raw = pair["liquidity"].get(key)
        if raw is None:
            continue
        try:
            # Unix seconds
            if isinstance(raw, (int, float)):
                eta = float(raw) - time.time()
                return eta / 86400.0
            if isinstance(raw, str) and raw.isdigit():
                eta = float(raw) / 1000.0 - time.time()
                return eta / 86400.0
        except Exception:
            continue
    locks = pair.get("locks") or pair.get("lockInfo")
    if isinstance(locks, list) and locks:
        # unknown schema — flag soft warning only
        return None
    return None


def _parse_tx_token_sell_amount_ui(tx: dict[str, Any]) -> float:
    """Best-effort sold token UI amount from Birdeye tx shape variants."""
    side = str(tx.get("side") or tx.get("type") or "").lower()
    if "sell" not in side and "swap" not in side:
        return 0.0
    for k in ("amount", "tokenAmount", "baseAmount", "fromTokenAmount", "sellAmount", "qty"):
        v = tx.get(k)
        try:
            if v is not None:
                return float(v)
        except (TypeError, ValueError):
            continue
    return 0.0


def _creator_sell_amount_early_ui(
    recent_txs: list[dict[str, Any]],
    creator_wallet: Optional[str],
    token_creation_ts: Optional[float],
) -> float:
    """Total creator wallet SELL amount (UI) in first ~5 minutes window."""
    if not creator_wallet or not recent_txs:
        return 0.0
    cw = creator_wallet.lower()
    now = time.time()
    start = token_creation_ts or now
    cutoff = start - 30
    sold = 0.0
    for tx in recent_txs:
        from_addr = (
            str(tx.get("from") or tx.get("owner") or tx.get("address") or tx.get("trader") or "").lower()
        )
        if from_addr != cw:
            continue
        ts = tx.get("blockUnixTime") or tx.get("block_unix_time") or tx.get("timestamp")
        try:
            tsf = float(ts) if ts is not None else now
        except (TypeError, ValueError):
            tsf = now
        if tsf < cutoff:
            continue
        if tsf > start + 300:  # 5 min window
            continue
        sold += _parse_tx_token_sell_amount_ui(tx)
    return sold


async def analyze_pre_entry(
    canonical_mint: str,
    creator_wallet: Optional[str],
    token_creation_ts: Optional[float],
    pair_hint: Optional[dict[str, Any]] = None,
    metrics_hint: Optional[dict[str, float]] = None,
) -> RugVerdict:
    """
    Called after baseline MemeGuard filters pass — last gate before simulated/live entry.
    """
    settings = get_settings()
    v = RugVerdict()

    pair, metrics = await get_best_pair_metrics(canonical_mint)
    if pair is None:
        pair = pair_hint or {}
    if metrics_hint:
        metrics = {**metrics, **metrics_hint}

    unlock_days = _pair_lp_unlock_days(pair or {})
    v.meta["lp_unlock_days_est"] = unlock_days
    if unlock_days is not None and unlock_days < settings.rug_lp_unlock_min_days:
        v.reasons.append(f"lp_unlock_soon_{unlock_days:.2f}d")
        v.skip_entry = True
        v.severity = RugSeverity.CRITICAL

    txs = await fetch_recent_trades(canonical_mint, limit=80)
    sold_ui = _creator_sell_amount_early_ui(txs, creator_wallet, token_creation_ts)
    v.meta["creator_early_sold_ui"] = sold_ui
    if creator_wallet:
        cur_ui = await get_wallet_token_balance_raw_ui(canonical_mint, creator_wallet)
        base = sold_ui + max(cur_ui, 0.0)
        sold_pct = (sold_ui / base) * 100.0 if base > 0 else 0.0
        v.meta["creator_early_sold_pct"] = sold_pct
        if sold_pct >= settings.rug_dev_early_sell_pct_threshold:
            v.reasons.append(f"creator_early_sell_{sold_pct:.1f}pct")
            v.skip_entry = True
            v.severity = RugSeverity.CRITICAL
    # Bundled wallets heuristic: top20 concentration as proxy for linked cluster.
    # Without paid graph indexers, this is a conservative approximation.
    top20 = await get_top_holders_pct(canonical_mint, limit=20)
    v.meta["top20_holders_pct"] = top20
    if top20 is not None and top20 > settings.rug_bundled_wallets_max_pct:
        v.reasons.append(f"bundled_wallets_heur_top20_{top20:.1f}pct")
        v.skip_entry = True
        v.severity = RugSeverity.CRITICAL


    honeypot = await fetch_honeypot_hints(canonical_mint)
    if honeypot.get("critical"):
        v.reasons.extend(honeypot.get("reasons") or [])
        v.skip_entry = True
        v.severity = RugSeverity.CRITICAL
    elif honeypot.get("warn"):
        v.reasons.extend(honeypot.get("reasons") or [])
        if _sev_rank(v.severity) < _sev_rank(RugSeverity.WARN):
            v.severity = RugSeverity.WARN

    if volume_spike_then_fade(canonical_mint):
        v.reasons.append("volume_spike_then_fade")
        v.skip_entry = True
        v.severity = RugSeverity.CRITICAL

    if v.skip_entry:
        logger.info("Rug layer SKIP %s: %s", canonical_mint, v.reasons)
    elif v.reasons:
        logger.info("Rug layer WARN %s: %s", canonical_mint, v.reasons)
    return v


def _sev_rank(s: str) -> int:
    return {RugSeverity.OK: 0, RugSeverity.WARN: 1, RugSeverity.CRITICAL: 2}.get(s, 0)


async def analyze_open_position(
    canonical_mint: str,
    creator_wallet: Optional[str],
    position_opened_at: datetime,
) -> RugVerdict:
    """
    Lighter path while holding — focuses on tape + honeypot flags + holder shifts.
    Emergency exit does not require every signal; CRITICAL flips emergency_exit.
    """
    settings = get_settings()
    v = RugVerdict()
    now = time.time()
    poa = position_opened_at
    if poa.tzinfo is None:
        poa = poa.replace(tzinfo=timezone.utc)
    opened_ts = poa.timestamp()
    age_min = (now - opened_ts) / 60.0

    txs = await fetch_recent_trades(canonical_mint, limit=40)
    if age_min <= 6.0 and creator_wallet:
        sold_ui = _creator_sell_amount_early_ui(txs, creator_wallet, opened_ts)
        cur_ui = await get_wallet_token_balance_raw_ui(canonical_mint, creator_wallet)
        base = sold_ui + max(cur_ui, 0.0)
        sold_pct = (sold_ui / base) * 100.0 if base > 0 else 0.0
        if sold_pct >= settings.rug_dev_early_sell_pct_threshold:
            v.reasons.append(f"creator_dump_while_holding_{sold_pct:.1f}pct")
            v.emergency_exit = True
            v.severity = RugSeverity.CRITICAL

    honeypot = await fetch_honeypot_hints(canonical_mint)
    if honeypot.get("critical"):
        v.reasons.extend(honeypot.get("reasons") or [])
        v.emergency_exit = True
        v.severity = RugSeverity.CRITICAL

    if volume_spike_then_fade(canonical_mint):
        v.reasons.append("volume_spike_then_fade_hold")
        v.emergency_exit = True
        v.severity = RugSeverity.CRITICAL

    ov = await fetch_token_overview(canonical_mint)
    # Some Birdeye payloads expose liquidity removing flags — best-effort parse
    if isinstance(ov, dict):
        for k in ("isSus", "isScam", "rugPull", "rug"):
            val = ov.get(k)
            if val is True:
                v.reasons.append(f"birdeye_flag_{k}")
                v.emergency_exit = True
                v.severity = RugSeverity.CRITICAL

    if v.emergency_exit:
        logger.warning("Rug EMERGENCY EXIT recommended %s: %s", canonical_mint, v.reasons)
    return v
