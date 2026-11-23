"""Portable typed records for durable plans and their audit trail."""

from datetime import datetime

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Shared metadata for portable application tables."""


class Plan(Base):
    """Plan header, request and aggregate INR results."""

    __tablename__ = "plans"

    plan_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    method: Mapped[str] = mapped_column(String(40))
    budget: Mapped[float] = mapped_column(Float)
    spend: Mapped[float] = mapped_column(Float)
    expected_profit: Mapped[float] = mapped_column(Float)
    request: Mapped[dict[str, object]] = mapped_column(JSON)
    metrics: Mapped[dict[str, object]] = mapped_column(JSON)
    allocation: Mapped[dict[str, object]] = mapped_column(JSON)


class PlanLine(Base):
    """An ordered JSON line belonging to one durable plan."""

    __tablename__ = "plan_lines"

    plan_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("plans.plan_id"), primary_key=True, index=True
    )
    position: Mapped[int] = mapped_column(Integer, primary_key=True)
    line: Mapped[dict[str, object]] = mapped_column(JSON)


class AuditLog(Base):
    """Transactional record of mutations to persisted entities."""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    action: Mapped[str] = mapped_column(String(80))
    entity: Mapped[str] = mapped_column(String(80))
    entity_id: Mapped[str] = mapped_column(String(36))
    payload: Mapped[dict[str, object]] = mapped_column(JSON)


class Frontier(Base):
    """Durable frontier payload and creation timestamp."""

    __tablename__ = "frontiers"

    frontier_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    payload: Mapped[dict[str, object]] = mapped_column(JSON)


class Backtest(Base):
    """Completed comparison payload, identified separately from its job."""

    __tablename__ = "backtests"

    backtest_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    payload: Mapped[dict[str, object]] = mapped_column(JSON)


class SimSession(Base):
    """Resumable operations state containing only public models and revealed facts."""

    __tablename__ = "sim_sessions"

    session_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    plan_id: Mapped[str] = mapped_column(String(36), ForeignKey("plans.plan_id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    state: Mapped[dict[str, object]] = mapped_column(JSON)
