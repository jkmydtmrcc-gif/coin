"""
Whale signal: within first 5 minutes after token discovery, detect large buy (~SOL notional).
Uses Birdeye recent trades when API key is set; otherwise returns False (strict mode off-whale).
GMGN-style proxy: large swap side=buy in USD terms mapped from trade object.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Any, Optional

from app.birdeye import fetch_recent_trades
from app.config import get_settings

logger = logging.getLogger(__name__)

# SOL rough USD for notionals when only SOL volume present (user can tune via env in future)
_DEFAULT_SOL_USD = 150.0


@dataclass
class WhaleSignal:
    detected: bool
    detail: str
    sol_estimate: float = 0.0


def _trade_buy_sol_estimate(tx: dict[str, Any]) -> tuple[float, str]:
    """
    Best-effort parse: Birdeye items often include side, volumeUSD, solVolume, etc.
    Returns (sol_equivalent, note).
    """
    side = (tx.get("side") or tx.get("type") or "").lower()
    if side and "sell" in side:
        return 0.0, "sell"

    vol_usd = float(tx.get("volumeUSD") or tx.get("volume_usd") or 0)
    sol_vol = float(tx.get("solVolume") or tx.get("sol_volume") or tx.get("volumeSOL") or 0)

    if sol_vol > 0:
        return sol_vol, "native_sol_field"
    if vol_usd > 0:
        return vol_usd / _DEFAULT_SOL_USD, "usd_over_estimate"
    return 0.0, "unknown"


async def detect_early_whale(
    mint: str,
    token_creation_ts: Optional[float],
) -> WhaleSignal:
    """
    token_creation_ts: unix seconds from PumpPortal event when available.
    """
    settings = get_settings()
    if not settings.birdeye_api_key:
        # Without Birdeye we cannot verify on-chain early whale cheaply without extra indexer
        return WhaleSignal(False, "no_birdeye_key_strict_off")

    trades = await fetch_recent_trades(mint, limit=80)
    if not trades:
        return WhaleSignal(False, "no_trades_yet")

    now = time.time()
    cutoff = now - 300.0  # 5 minutes wall clock window
    if token_creation_ts:
        cutoff = max(cutoff, token_creation_ts)

    max_sol = 0.0
    for t in trades:
        ts = t.get("blockUnixTime") or t.get("block_unix_time") or t.get("timestamp")
        try:
            tsf = float(ts) if ts is not None else now
        except (TypeError, ValueError):
            tsf = now
        if tsf < cutoff - 1:  # allow small drift
            continue
        sol_est, _note = _trade_buy_sol_estimate(t)
        if sol_est > max_sol:
            max_sol = sol_est

    if max_sol >= settings.whale_min_sol_buy:
        return WhaleSignal(True, f"large_early_buy~{max_sol:.2f}_sol_est", max_sol)

    return WhaleSignal(False, f"max_early_buy~{max_sol:.2f}_sol_est_below_threshold", max_sol)
