"""
Compatibility alias for teams expecting `paper_trading_simulator.py`.

Core implementation lives in `paper_trading.py`.
"""

from app.paper_trading import (
    PAPER_LOT_RAW,
    build_paper_position_row,
    persist_paper_open,
    simulate_exit_sol,
)

__all__ = [
    "PAPER_LOT_RAW",
    "build_paper_position_row",
    "persist_paper_open",
    "simulate_exit_sol",
]

