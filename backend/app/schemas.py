"""Pydantic schemas for API + internal events."""

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, Field


class RuntimeFlagsUpdate(BaseModel):
    auto_mode: Optional[bool] = None
    alert_only_mode: Optional[bool] = None
    kill_switch: Optional[bool] = None
    paper_mode: Optional[bool] = None
    total_sol_wallet: Optional[float] = Field(None, ge=0.1, le=1_000_000)
    max_sol_per_trade: Optional[float] = Field(None, ge=0.01, le=2.0)
    risk_percent_per_trade: Optional[float] = Field(None, ge=1.0, le=5.0)
    daily_loss_limit_sol: Optional[float] = Field(None, ge=0.1, le=1000)


class PositionOut(BaseModel):
    id: int
    mint: str
    symbol: str
    name: str
    entry_price_usd: float
    entry_sol: float
    opened_at: datetime
    status: str
    peak_price_usd: float
    sold_fraction: float
    is_paper: bool = False
    current_price_usd: float = 0.0
    unrealized_pnl_sol: float = 0.0
    unrealized_pct: float = 0.0


class AlertOut(BaseModel):
    id: int
    mint: str
    symbol: str
    message: str
    created_at: datetime
    payload: Optional[dict[str, Any]] = None


class LogLineOut(BaseModel):
    id: int
    level: str
    message: str
    created_at: datetime


class ClosedTradeOut(BaseModel):
    id: int
    mint: str
    symbol: str
    entry_price_usd: float
    exit_price_usd: float
    entry_sol: float
    exit_sol: float
    pnl_sol: float
    pnl_pct: float
    closed_at: datetime
    reason: str
    day_key: str
    is_paper: bool = False
    position_opened_at: Optional[datetime] = None


class DashboardState(BaseModel):
    auto_mode: bool
    alert_only_mode: bool
    kill_switch: bool
    paper_mode: bool
    total_sol_wallet: float
    max_sol_per_trade: float
    risk_percent_per_trade: float
    computed_trade_size_sol: float
    daily_loss_limit_sol: float
    daily_realized_pnl_sol: float
    open_positions: int
    dry_run_swaps: bool


class StatsBucket(BaseModel):
    trades: int
    wins: int
    losses: int
    win_rate_pct: float
    avg_win_sol: float
    avg_loss_sol: float
    total_realized_pnl_sol: float
    roi_pct: float


class StatsOut(BaseModel):
    paper: StatsBucket
    live: StatsBucket
    all: StatsBucket
