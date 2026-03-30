"""Birdeye public API (free tier with API key) — trades / overview when available."""

from __future__ import annotations

import logging
import time
from typing import Any, Optional

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)

# In-memory rate limit friendly cache: mint -> (ts, trades)
_trade_cache: dict[str, tuple[float, list[dict[str, Any]]]] = {}


async def fetch_recent_trades(mint: str, limit: int = 50) -> list[dict[str, Any]]:
    """
    Recent trades for pump/whale heuristic.
    Endpoint may vary by Birdeye version — falls back to empty list on error.
    """
    settings = get_settings()
    if not settings.birdeye_api_key:
        return []

    now = time.time()
    if mint in _trade_cache and now - _trade_cache[mint][0] < 5.0:
        return _trade_cache[mint][1]

    headers = {"X-API-KEY": settings.birdeye_api_key, "accept": "application/json"}
    url = f"{settings.birdeye_base_url}/defi/txs/token"
    params = {"address": mint, "offset": 0, "limit": limit}
    try:
        async with httpx.AsyncClient() as client:
            r = await client.get(url, headers=headers, params=params, timeout=20.0)
            if r.status_code != 200:
                logger.debug("Birdeye txs/token %s: %s", r.status_code, r.text[:200])
                return []
            data = r.json()
            txs = list(data.get("data", {}).get("items") or data.get("items") or [])
            _trade_cache[mint] = (now, txs)
            return txs
    except Exception as e:
        logger.warning("Birdeye fetch_recent_trades failed: %s", e)
        return []


async def fetch_honeypot_hints(mint: str) -> dict[str, Any]:
    """
    Best-effort 'honeypot-like' flags from Birdeye free endpoints.

    Response shape: { 'critical': bool, 'warn': bool, 'reasons': list[str] }
    """
    settings = get_settings()
    out: dict[str, Any] = {"critical": False, "warn": False, "reasons": []}
    if not settings.birdeye_api_key:
        return out

    headers = {"X-API-KEY": settings.birdeye_api_key, "accept": "application/json"}
    candidates = [
        f"{settings.birdeye_base_url}/defi/token_security",
        f"{settings.birdeye_base_url}/defi/v2/tokens/market_data",
    ]
    try:
        async with httpx.AsyncClient() as client:
            for url in candidates:
                try:
                    r = await client.get(url, headers=headers, params={"address": mint}, timeout=15.0)
                    if r.status_code != 200:
                        continue
                    payload = r.json()
                    data = payload.get("data") or payload.get("result") or payload
                    if not isinstance(data, dict):
                        continue
                    # Common boolean-ish keys across API versions
                    for k in ("is_honeypot", "honeypot", "cannotBuy", "cannotSell", "fake_token"):
                        v = data.get(k)
                        if v is True or v == 1:
                            out["critical"] = True
                            out["reasons"].append(f"security_{k}")
                    for k in ("is_sus", "isSus", "high_risk"):
                        v = data.get(k)
                        if v is True or v == 1:
                            out["warn"] = True
                            out["reasons"].append(f"security_{k}")
                    if out["critical"] or out["reasons"]:
                        break
                except Exception:
                    continue
    except Exception as e:
        logger.debug("fetch_honeypot_hints failed: %s", e)
    return out


async def fetch_token_overview(mint: str) -> dict[str, Any]:
    """Optional overview (holder stats vary by plan)."""
    settings = get_settings()
    if not settings.birdeye_api_key:
        return {}
    headers = {"X-API-KEY": settings.birdeye_api_key, "accept": "application/json"}
    url = f"{settings.birdeye_base_url}/defi/token_overview"
    try:
        async with httpx.AsyncClient() as client:
            r = await client.get(url, headers=headers, params={"address": mint}, timeout=20.0)
            if r.status_code != 200:
                return {}
            return r.json().get("data") or {}
    except Exception as e:
        logger.warning("Birdeye overview failed: %s", e)
        return {}


async def fetch_holders_count(mint: str) -> Optional[int]:
    """Best-effort holder count from Birdeye overview payload variants."""
    data = await fetch_token_overview(mint)
    if not data:
        return None
    for k in ("holder", "holders", "holderCount", "uniqueHolders"):
        v = data.get(k)
        try:
            if v is not None:
                return int(v)
        except (TypeError, ValueError):
            continue
    return None
