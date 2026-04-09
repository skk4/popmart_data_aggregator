"""
Pydantic 数据模型 — 定义所有 API 的请求/响应格式。
"""
from __future__ import annotations

from datetime import date, datetime
from typing import List, Optional

from pydantic import BaseModel, Field


# ── 日线行情 ──────────────────────────────────────
class StockDaily(BaseModel):
    date: date
    open: float
    high: float
    low: float
    close: float
    volume: int


class StockDailyQuery(BaseModel):
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    limit: int = Field(default=365, ge=1, le=3000)


# ── 产品发布事件 ──────────────────────────────────
class ProductEvent(BaseModel):
    id: Optional[str] = None
    date: date
    title: str
    category: str = Field(
        default="blind_box",
        description="blind_box | collaboration | store | exhibition | other",
    )
    ip_name: Optional[str] = None
    description: Optional[str] = None
    importance: int = Field(default=3, ge=1, le=5)


class ProductEventCreate(BaseModel):
    date: date
    title: str
    category: str = "blind_box"
    ip_name: Optional[str] = None
    description: Optional[str] = None
    importance: int = Field(default=3, ge=1, le=5)


# ── 财务数据 ──────────────────────────────────────
class FinanceReport(BaseModel):
    report_date: date
    report_type: str = Field(description="annual | interim | quarterly")
    revenue: Optional[float] = None
    revenue_yoy: Optional[float] = None
    net_profit: Optional[float] = None
    net_profit_yoy: Optional[float] = None
    gross_margin: Optional[float] = None
    net_margin: Optional[float] = None
    roe: Optional[float] = None


class FinanceIndicator(BaseModel):
    metric: str
    value: float
    period: str
    unit: str = ""


# ── 周期事件 ──────────────────────────────────────
class CycleEvent(BaseModel):
    id: str
    name: str
    category: str = Field(
        description="ecommerce | earnings | seasonal | macro",
    )
    start_date: str  # MM-DD 或 YYYY-MM-DD
    end_date: Optional[str] = None
    recurrence: str = Field(default="yearly", description="yearly | quarterly | monthly | once")
    impact_level: int = Field(default=3, ge=1, le=5)
    description: Optional[str] = None


# ── 舆情热度 ──────────────────────────────────────
class SentimentData(BaseModel):
    date: date
    keyword: str
    index_value: float
    source: str = "baidu_index"


# ── 通用响应 ──────────────────────────────────────
class ApiResponse(BaseModel):
    success: bool = True
    message: str = "ok"
    data: Optional[object] = None


class OverviewData(BaseModel):
    stock_code: str
    stock_name: str
    latest_price: Optional[float] = None
    price_change_pct: Optional[float] = None
    latest_date: Optional[date] = None
    total_trading_days: int = 0
    upcoming_events: List[ProductEvent] = []
    upcoming_cycles: List[CycleEvent] = []
    latest_finance: Optional[FinanceReport] = None
