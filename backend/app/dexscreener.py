"""DexScreener public API — pairs, liquidity, volume, short timeframe price change."""

from __future__ import annotations

import logging
from typing import Any, Optional

import httpx

logger = logging.getLogger(__name__)

DEXSCREENER_TOKEN_URL = "https://api.dexscreener.com/latest/dex/tokens/{mint}"


async def fetch_token_pairs(mint: str) -> list[dict[str, Any]]:
    url = DEXSCREENER_TOKEN_URL.format(mint=mint)
    try:
        async with httpx.AsyncClient() as client:
            r = await client.get(url, timeout=20.0)
            r.raise_for_status()
            data = r.json()
            return list(data.get("pairs") or [])
    except Exception as e:
        logger.warning("DexScreener fetch failed for %s: %s", mint, e)
        return []


def pick_best_pair(pairs: list[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """Prefer Solana pair with highest liquidity USD."""
    sol_pairs = [p for p in pairs if (p.get("chainId") == "solana" or p.get("chainId") == "Solana")]
    use = sol_pairs or pairs
    if not use:
        return None
    return max(use, key=lambda p: float(p.get("liquidity", {}).get("usd") or 0))


def extract_metrics(pair: dict[str, Any]) -> dict[str, float]:
    """Normalized metrics for filters and display."""
    liq = float(pair.get("liquidity", {}).get("usd") or 0)
    vol_m5 = float(pair.get("volume", {}).get("m5") or 0)
    chg_m5 = float(pair.get("priceChange", {}).get("m5") or 0)
    chg_m15 = float(pair.get("priceChange", {}).get("m15") or 0)
    price = float(pair.get("priceUsd") or 0)
    fdv = float(pair.get("fdv") or 0)
    return {
        "liquidity_usd": liq,
        "volume_5m_usd": vol_m5,
        "price_change_5m_pct": chg_m5,
        "price_change_15m_pct": chg_m15,
        "price_usd": price,
        "fdv_usd": fdv,
    }


async def get_best_pair_metrics(mint: str) -> tuple[Optional[dict[str, Any]], dict[str, float]]:
    pairs = await fetch_token_pairs(mint)
    best = pick_best_pair(pairs)
    if not best:
        return None, {}
    return best, extract_metrics(best)
