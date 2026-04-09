"""
股票行情相关 API 路由。
"""
from fastapi import APIRouter, Query
from typing import Optional

from backend.collectors.stock_collector import collect_stock_daily, read_stock_daily
from backend.config import DEFAULT_STOCK_CODE
from backend.models.schemas import ApiResponse

router = APIRouter(prefix="/api/stock", tags=["Stock"])


@router.get("/daily")
async def get_daily(
    stock_code: str = Query(DEFAULT_STOCK_CODE, description="港股代码"),
    start_date: Optional[str] = Query(None, description="起始日期 YYYY-MM-DD"),
    end_date: Optional[str] = Query(None, description="结束日期 YYYY-MM-DD"),
    limit: int = Query(365, ge=1, le=3000, description="返回记录数上限"),
):
    """获取日线行情数据。"""
    data = read_stock_daily(stock_code, start_date, end_date, limit)
    return ApiResponse(data=data, message=f"共 {len(data)} 条记录")


@router.post("/refresh")
async def refresh_daily(
    stock_code: str = Query(DEFAULT_STOCK_CODE),
    force_full: bool = Query(False, description="是否强制全量刷新"),
):
    """触发行情数据刷新。"""
    result = collect_stock_daily(stock_code=stock_code, force_full=force_full)
    return ApiResponse(
        success=result.get("success", False),
        message=result.get("message", ""),
        data=result,
    )
