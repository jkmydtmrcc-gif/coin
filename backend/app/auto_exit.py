"""Backward-compatible import path — implementation lives in `smart_exit`."""

from app.smart_exit import evaluate_position, tick_all_open_positions

__all__ = ["evaluate_position", "tick_all_open_positions"]
