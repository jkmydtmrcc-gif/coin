"""
Lightweight Solana JSON-RPC helpers (no Helius — any RPC URL works).
Used for supply, largest accounts (top holders %), and creator balance %.
"""

from __future__ import annotations

import logging
from typing import Any, Optional

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)

WSOL_MINT = "So11111111111111111111111111111111111111112"


async def _rpc_call(client: httpx.AsyncClient, method: str, params: list[Any]) -> dict[str, Any]:
    settings = get_settings()
    body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    r = await client.post(settings.solana_rpc_url, json=body, timeout=30.0)
    r.raise_for_status()
    data = r.json()
    if "error" in data and data["error"]:
        raise RuntimeError(f"RPC {method}: {data['error']}")
    return data.get("result", {})


async def get_token_decimals(mint: str) -> int:
    """Return SPL mint decimals (default 6 on failure)."""
    try:
        async with httpx.AsyncClient() as client:
            res = await _rpc_call(
                client,
                "getAccountInfo",
                [
                    mint,
                    {"encoding": "jsonParsed"},
                ],
            )
            val = res.get("value")
            if not val or "parsed" not in val.get("data", {}):
                return 6
            info = val["data"]["parsed"].get("info") or {}
            return int(info.get("decimals", 6))
    except Exception as e:
        logger.warning("get_token_decimals failed for %s: %s", mint, e)
        return 6


async def get_token_supply_ui_amount(mint: str) -> Optional[float]:
    """Total supply as UI amount (float)."""
    try:
        async with httpx.AsyncClient() as client:
            res = await _rpc_call(client, "getTokenSupply", [mint])
            v = res.get("value") or {}
            ui = v.get("uiAmount")
            if ui is not None:
                return float(ui)
            amt = v.get("amount")
            dec = int(v.get("decimals", 0))
            if amt is None:
                return None
            return float(int(amt)) / (10**dec)
    except Exception as e:
        logger.warning("get_token_supply_ui_amount failed for %s: %s", mint, e)
        return None


async def get_top_holders_pct(mint: str, limit: int = 10) -> Optional[float]:
    """Sum of top `limit` token accounts by balance as % of total supply."""
    try:
        async with httpx.AsyncClient() as client:
            supply_ui = await get_token_supply_ui_amount(mint)
            if not supply_ui or supply_ui <= 0:
                return None

            res = await _rpc_call(
                client,
                "getTokenLargestAccounts",
                [mint],
            )
            values = res.get("value") or []
            top = values[: max(limit, 1)]
            total_raw = 0.0
            for acc in top:
                amt = acc.get("amount")
                if amt is None:
                    continue
                # amount is string uint in smallest units
                total_raw += float(acc.get("uiAmount") or 0)
            pct = (total_raw / supply_ui) * 100.0
            return min(pct, 100.0)
    except Exception as e:
        logger.warning("get_top_holders_pct failed for %s: %s", mint, e)
        return None


async def get_top10_holders_pct(mint: str) -> Optional[float]:
    return await get_top_holders_pct(mint, limit=10)


async def get_wallet_token_balance_raw_ui(mint: str, owner: str) -> float:
    """Owner's token balance for mint (UI amount)."""
    try:
        async with httpx.AsyncClient() as client:
            res = await _rpc_call(
                client,
                "getTokenAccountsByOwner",
                [
                    owner,
                    {"mint": mint},
                    {"encoding": "jsonParsed"},
                ],
            )
            total = 0.0
            for acc in res.get("value") or []:
                parsed = acc.get("account", {}).get("data", {}).get("parsed", {})
                info = parsed.get("info") or {}
                tok = info.get("tokenAmount") or {}
                ui = tok.get("uiAmount")
                if ui is not None:
                    total += float(ui)
            return total
    except Exception as e:
        logger.warning("get_wallet_token_balance_raw_ui failed %s %s: %s", mint, owner, e)
        return 0.0


async def get_creator_holdings_pct(mint: str, creator_wallet: Optional[str]) -> Optional[float]:
    """Creator wallet holdings as % of supply. None if unknown creator or RPC fail."""
    if not creator_wallet:
        return None
    supply = await get_token_supply_ui_amount(mint)
    if not supply or supply <= 0:
        return None
    bal = await get_wallet_token_balance_raw_ui(mint, creator_wallet)
    return (bal / supply) * 100.0
