"""ORM models — positions, closed trades, runtime flags, alert log."""

from __future__ import annotations

import enum
from datetime import datetime
from typing import Optional

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class PositionStatus(str, enum.Enum):
    OPEN = "open"
    CLOSING = "closing"
    CLOSED = "closed"


class AppRuntimeFlags(Base):
    __tablename__ = "app_runtime_flags"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # Single-row convention: id always 1
    auto_mode: Mapped[bool] = mapped_column(Boolean, default=False)
    alert_only_mode: Mapped[bool] = mapped_column(Boolean, default=True)
    kill_switch: Mapped[bool] = mapped_column(Boolean, default=False)
    total_sol_wallet: Mapped[float] = mapped_column(Float, default=10.0)
    max_sol_per_trade: Mapped[float] = mapped_column(Float, default=0.5)
    risk_percent_per_trade: Mapped[float] = mapped_column(Float, default=5.0)
    daily_loss_limit_sol: Mapped[float] = mapped_column(Float, default=2.5)
    daily_realized_pnl_sol: Mapped[float] = mapped_column(Float, default=0.0)
    daily_reset_utc_date: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    # True = simulate fills (Paper); False = real Jupiter wallet mode
    paper_mode: Mapped[bool] = mapped_column(Boolean, default=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class Position(Base):
    __tablename__ = "positions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    mint: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    symbol: Mapped[str] = mapped_column(String(32), default="UNKNOWN")
    name: Mapped[str] = mapped_column(String(128), default="")

    entry_price_usd: Mapped[float] = mapped_column(Float, default=0.0)
    entry_sol: Mapped[float] = mapped_column(Float, default=0.0)
    token_amount_raw: Mapped[str] = mapped_column(String(64), default="0")
    decimals: Mapped[int] = mapped_column(Integer, default=6)

    opened_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    status: Mapped[str] = mapped_column(String(16), default=PositionStatus.OPEN.value)

    peak_price_usd: Mapped[float] = mapped_column(Float, default=0.0)
    creator_wallet: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    # Fractions already sold 0..1 (tiers + partials)
    sold_fraction: Mapped[float] = mapped_column(Float, default=0.0)

    # Exit state machine: which tiers fired
    tier_200_done: Mapped[bool] = mapped_column(Boolean, default=False)
    tier_500_done: Mapped[bool] = mapped_column(Boolean, default=False)
    tier_1000_done: Mapped[bool] = mapped_column(Boolean, default=False)
    time_exit_done: Mapped[bool] = mapped_column(Boolean, default=False)

    # Remaining position uses trailing from peak after tiers
    # JSON small dict for debug: last prices etc.
    meta: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)

    is_paper: Mapped[bool] = mapped_column(Boolean, default=False, index=True)

    closed_trades: Mapped[list["ClosedTrade"]] = relationship(back_populates="position", foreign_keys="ClosedTrade.position_id")


class ClosedTrade(Base):
    __tablename__ = "closed_trades"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    position_id: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("positions.id"), nullable=True)
    mint: Mapped[str] = mapped_column(String(64), index=True)
    symbol: Mapped[str] = mapped_column(String(32), default="UNKNOWN")

    entry_price_usd: Mapped[float] = mapped_column(Float, default=0.0)
    exit_price_usd: Mapped[float] = mapped_column(Float, default=0.0)
    entry_sol: Mapped[float] = mapped_column(Float, default=0.0)
    exit_sol: Mapped[float] = mapped_column(Float, default=0.0)
    pnl_sol: Mapped[float] = mapped_column(Float, default=0.0)
    pnl_pct: Mapped[float] = mapped_column(Float, default=0.0)

    closed_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    reason: Mapped[str] = mapped_column(String(64), default="")
    day_key: Mapped[str] = mapped_column(String(16), index=True)  # YYYY-MM-DD local summary tz

    is_paper: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    position_opened_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    position: Mapped[Optional[Position]] = relationship(
        back_populates="closed_trades",
        foreign_keys=[position_id],
    )


class AlertLog(Base):
    __tablename__ = "alert_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    mint: Mapped[str] = mapped_column(String(64), index=True)
    symbol: Mapped[str] = mapped_column(String(32), default="")
    message: Mapped[str] = mapped_column(Text, default="")
    payload: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class DashboardLog(Base):
    __tablename__ = "dashboard_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    level: Mapped[str] = mapped_column(String(16), default="INFO")
    message: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
