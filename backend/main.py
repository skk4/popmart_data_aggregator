"""
泡泡玛特数据聚合平台 — FastAPI 应用入口。

启动方式:
    cd popmart_data_aggregator
    python -m uvicorn backend.main:app --reload --port 8000
"""
from __future__ import annotations

import json
import logging
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from backend.collectors.finance_collector import get_finance_reports, init_db
from backend.collectors.stock_collector import read_stock_daily
from backend.config import (
    API_HOST,
    API_PORT,
    BASE_DIR,
    CORS_ORIGINS,
    DATA_DIR,
    DEFAULT_STOCK_CODE,
    DEFAULT_STOCK_NAME,
)
from backend.models.schemas import ApiResponse
from backend.routes import cycle, finance, product, stock

# ── 日志配置 ────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


# ── 生命周期 ────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用启动/关闭时的初始化逻辑。"""
    logger.info("🚀 泡泡玛特数据聚合平台启动中 ...")
    # 初始化数据库
    init_db()
    logger.info("✅ 数据库初始化完成")
    yield
    logger.info("👋 应用关闭")


# ── FastAPI 应用 ───────────────────────────────────
app = FastAPI(
    title="泡泡玛特数据聚合平台",
    description="上市公司数据收集聚合平台 — 以泡泡玛特 (09992.HK) 为示例",
    version="1.0.0",
    lifespan=lifespan,
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── 注册路由 ────────────────────────────────────────
app.include_router(stock.router)
app.include_router(product.router)
app.include_router(finance.router)
app.include_router(cycle.router)


# ── 概览接口 ────────────────────────────────────────
@app.get("/api/overview", tags=["Overview"])
async def overview():
    """
    仪表盘概览数据 — 聚合各模块最新信息。
    """
    # 最新行情
    daily = read_stock_daily(DEFAULT_STOCK_CODE, limit=5)
    latest_price = None
    price_change_pct = None
    latest_date = None
    total_days = 0

    if daily:
        last = daily[-1]
        latest_price = last["close"]
        latest_date = last["date"]
        if len(daily) >= 2:
            prev = daily[-2]
            if prev["close"] and prev["close"] != 0:
                price_change_pct = round((last["close"] / prev["close"] - 1) * 100, 2)
        total_days = len(read_stock_daily(DEFAULT_STOCK_CODE, limit=9999))

    # 近期产品事件
    products_file = DATA_DIR / "products.json"
    upcoming_events = []
    if products_file.exists():
        with open(products_file, "r", encoding="utf-8") as f:
            all_events = json.load(f)
        today = date.today().isoformat()
        upcoming_events = [
            e for e in all_events if e.get("date", "") >= today
        ][:5]

    # 近期周期事件
    cycles_file = DATA_DIR / "cycles.json"
    upcoming_cycles = []
    if cycles_file.exists():
        with open(cycles_file, "r", encoding="utf-8") as f:
            all_cycles = json.load(f)
        upcoming_cycles = all_cycles[:5]

    # 最新财务数据
    reports = get_finance_reports(DEFAULT_STOCK_CODE, limit=1)
    latest_finance = reports[0] if reports else None

    return ApiResponse(data={
        "stock_code": DEFAULT_STOCK_CODE,
        "stock_name": DEFAULT_STOCK_NAME,
        "latest_price": latest_price,
        "price_change_pct": price_change_pct,
        "latest_date": latest_date,
        "total_trading_days": total_days,
        "upcoming_events": upcoming_events,
        "upcoming_cycles": upcoming_cycles,
        "latest_finance": latest_finance,
    })


@app.get("/api/health", tags=["System"])
async def health_check():
    """健康检查。"""
    return {"status": "ok", "time": datetime.now().isoformat()}


# ── 静态文件服务 ─────────────────────────────────────
FRONTEND_DIR = BASE_DIR.parent / "frontend"
if FRONTEND_DIR.exists():
    app.mount("/assets", StaticFiles(directory=str(FRONTEND_DIR)), name="static")

    @app.get("/", tags=["Frontend"])
    async def serve_frontend():
        """提供前端页面。"""
        return FileResponse(str(FRONTEND_DIR / "index.html"))


# ── 直接运行 ────────────────────────────────────────
if __name__ == "__main__":
    import uvicorn
    uvicorn.run("backend.main:app", host=API_HOST, port=API_PORT, reload=True)
