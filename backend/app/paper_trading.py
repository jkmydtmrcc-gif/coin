"""
Paper (simulated) trading helpers — zero chain execution, mark-to-market using DexScreener USD prints.

Virtual lot sizing uses a large integer `token_amount_raw` so we can reuse the same tier + slice math
as live mode; SOL proceeds for a slice follow a linear USD revalue model (see `simulate_exit_sol`).
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.ids import paper_storage_mint
from app.models import Position, PositionStatus

logger = logging.getLogger(__name__)

# Fixed virtual granularity (paper only) — keeps sell_raw math stable vs. huge ints
PAPER_LOT_RAW = 1_000_000_000


def simulate_exit_sol(entry_sol_fraction: float, entry_price_usd: float, exit_price_usd: float) -> float:
    """
    Estimate SOL returned for a partial exit assuming USD price drives token mark (SOL/USD held flat).
    """
    if entry_price_usd <= 0:
        return 0.0
    return max(entry_sol_fraction, 0.0) * (exit_price_usd / entry_price_usd)


def build_paper_position_row(
    canonical_mint: str,
    symbol: str,
    name: str,
    entry_price_usd: float,
    entry_sol: float,
    creator_wallet: Optional[str],
) -> Position:
    """Create an ORM row (not persisted) for a simulated long."""
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    return Position(
        mint=paper_storage_mint(canonical_mint),
        symbol=symbol[:32],
        name=name[:128],
        entry_price_usd=entry_price_usd,
        entry_sol=entry_sol,
        token_amount_raw=str(PAPER_LOT_RAW),
        decimals=9,
        opened_at=now,
        status=PositionStatus.OPEN.value,
        peak_price_usd=entry_price_usd,
        creator_wallet=creator_wallet,
        is_paper=True,
        meta={
            "initial_raw": str(PAPER_LOT_RAW),
            "canonical_mint": canonical_mint,
            "simulation": "paper_v1",
        },
    )


async def persist_paper_open(session: AsyncSession, pos: Position) -> Position:
    session.add(pos)
    await session.commit()
    await session.refresh(pos)
    logger.info(
        "PAPER OPEN %s spend=%.4f SOL @ $%.8f",
        pos.meta.get("canonical_mint") if pos.meta else pos.mint,
        pos.entry_sol,
        pos.entry_price_usd,
    )
    return pos
