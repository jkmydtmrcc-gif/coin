"""
Jupiter v6 quote + swap — SOL ↔ SPL. Signs and submits via configured RPC.
Dry-run mode returns simulated success without broadcasting.
"""

from __future__ import annotations

import base64
import logging
from dataclasses import dataclass
from typing import Any, Optional

import httpx
from base58 import b58decode
from solders.keypair import Keypair
from solders.message import to_bytes_versioned
from solders.transaction import VersionedTransaction

from app.config import get_settings
from app.rpc_solana import WSOL_MINT

logger = logging.getLogger(__name__)


@dataclass
class SwapResult:
    ok: bool
    tx_signature: Optional[str]
    error: Optional[str]
    out_amount_raw: str
    quote: dict[str, Any]


def _load_keypair() -> Keypair:
    settings = get_settings()
    if not settings.solana_private_key:
        raise ValueError("SOLANA_PRIVATE_KEY not set")
    secret = b58decode(settings.solana_private_key.strip())
    return Keypair.from_bytes(secret)


async def _get_quote(params: dict[str, Any]) -> dict[str, Any]:
    settings = get_settings()
    async with httpx.AsyncClient() as client:
        r = await client.get(settings.jupiter_quote_url, params=params, timeout=30.0)
        r.raise_for_status()
        return r.json()


async def _post_swap(quote: dict[str, Any], user_pubkey: str) -> str:
    settings = get_settings()
    body = {
        "quoteResponse": quote,
        "userPublicKey": user_pubkey,
        "wrapAndUnwrapSol": True,
        "dynamicComputeUnitLimit": True,
        "prioritizationFeeLamports": "auto",
    }
    async with httpx.AsyncClient() as client:
        r = await client.post(settings.jupiter_swap_url, json=body, timeout=45.0)
        r.raise_for_status()
        data = r.json()
        return str(data["swapTransaction"])


async def _rpc_send_tx(base64_tx: str) -> str:
    settings = get_settings()
    body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "sendTransaction",
        "params": [
            base64_tx,
            {
                "encoding": "base64",
                "skipPreflight": False,
                "maxRetries": 3,
            },
        ],
    }
    async with httpx.AsyncClient() as client:
        r = await client.post(settings.solana_rpc_url, json=body, timeout=60.0)
        r.raise_for_status()
        data = r.json()
        if data.get("error"):
            raise RuntimeError(str(data["error"]))
        return str(data["result"])


def _sign_versioned_tx(swap_tx_b64: str, keypair: Keypair) -> str:
    """Sign Jupiter-returned versioned tx (first signer = user wallet)."""
    raw = base64.b64decode(swap_tx_b64)
    tx = VersionedTransaction.from_bytes(raw)
    sig = keypair.sign_message(to_bytes_versioned(tx.message))
    tx_signed = VersionedTransaction.populate(tx.message, [sig])
    return base64.b64encode(bytes(tx_signed)).decode("utf-8")


async def swap_sol_to_token(
    output_mint: str,
    sol_amount: float,
    slippage_bps: int = 150,
) -> SwapResult:
    """Buy meme token with SOL."""
    settings = get_settings()
    lamports = int(round(sol_amount * 1e9))
    if lamports <= 0:
        return SwapResult(False, None, "invalid_lamports", "", {})

    params = {
        "inputMint": WSOL_MINT,
        "outputMint": output_mint,
        "amount": str(lamports),
        "slippageBps": slippage_bps,
        "onlyDirectRoutes": False,
        "asLegacyTransaction": False,
    }
    try:
        quote = await _get_quote(params)
    except Exception as e:
        logger.exception("Jupiter quote buy failed")
        return SwapResult(False, None, str(e), "", {})

    out_amt = str(quote.get("outAmount") or "0")
    if settings.dry_run_swaps:
        logger.info("[DRY_RUN] Would buy %s SOL -> %s outAmount %s", sol_amount, output_mint, out_amt)
        return SwapResult(True, "DRY_RUN", None, out_amt, quote)

    try:
        kp = _load_keypair()
        pubkey = str(kp.pubkey())
        swap_b64 = await _post_swap(quote, pubkey)
        signed_b64 = _sign_versioned_tx(swap_b64, kp)
        sig = await _rpc_send_tx(signed_b64)
        return SwapResult(True, sig, None, out_amt, quote)
    except Exception as e:
        logger.exception("Jupiter swap buy failed")
        return SwapResult(False, None, str(e), out_amt, quote)


async def swap_token_to_sol(
    input_mint: str,
    token_amount_raw: str,
    slippage_bps: int = 250,
) -> SwapResult:
    """Sell token amount (raw integer string) to SOL."""
    settings = get_settings()
    if int(token_amount_raw) <= 0:
        return SwapResult(False, None, "zero_amount", "0", {})

    params = {
        "inputMint": input_mint,
        "outputMint": WSOL_MINT,
        "amount": token_amount_raw,
        "slippageBps": slippage_bps,
        "onlyDirectRoutes": False,
        "asLegacyTransaction": False,
    }
    try:
        quote = await _get_quote(params)
    except Exception as e:
        logger.exception("Jupiter quote sell failed")
        return SwapResult(False, None, str(e), "0", {})

    out_amt = str(quote.get("outAmount") or "0")
    if settings.dry_run_swaps:
        logger.info("[DRY_RUN] Would sell mint=%s amount=%s lamports_out=%s", input_mint, token_amount_raw, out_amt)
        return SwapResult(True, "DRY_RUN", None, out_amt, quote)

    try:
        kp = _load_keypair()
        pubkey = str(kp.pubkey())
        swap_b64 = await _post_swap(quote, pubkey)
        signed_b64 = _sign_versioned_tx(swap_b64, kp)
        sig = await _rpc_send_tx(signed_b64)
        return SwapResult(True, sig, None, out_amt, quote)
    except Exception as e:
        logger.exception("Jupiter swap sell failed")
        return SwapResult(False, None, str(e), out_amt, quote)


def lamports_to_sol(lamports: int) -> float:
    return lamports / 1e9
