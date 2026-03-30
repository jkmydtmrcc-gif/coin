"""
Canonical vs DB storage mint IDs.

Paper positions use a synthetic mint key so we keep SQLite UNIQUE(mint) without migration pain,
while Jupiter/Dex always see the real pump.fun mint.
"""

from __future__ import annotations

PAPER_MINT_PREFIX = "pg|"


def paper_storage_mint(canonical_mint: str) -> str:
    """Internal primary key for a simulated position (not a chain mint)."""
    return f"{PAPER_MINT_PREFIX}{canonical_mint}"


def is_paper_storage_mint(stored_mint: str) -> bool:
    return stored_mint.startswith(PAPER_MINT_PREFIX)


def to_canonical_mint(stored_mint: str) -> str:
    """Strip paper prefix for DexScreener / Birdeye / Jupiter."""
    return stored_mint[len(PAPER_MINT_PREFIX) :] if is_paper_storage_mint(stored_mint) else stored_mint
