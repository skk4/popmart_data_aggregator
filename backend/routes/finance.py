"""
财务数据 API 路由。
"""
from fastapi import APIRouter, Query

from backend.collectors.finance_collector import (
    collect_finance_indicators,
    collect_finance_reports,
    get_finance_indicators,
    get_finance_reports,
)
from backend.config import DEFAULT_STOCK_CODE
from backend.models.schemas import ApiResponse

router = APIRouter(prefix="/api/finance", tags=["Finance"])


@router.get("/reports")
async def list_reports(
    stock_code: str = Query(DEFAULT_STOCK_CODE),
    limit: int = Query(20, ge=1, le=100),
):
    """获取财务报表数据。"""
    data = get_finance_reports(stock_code, limit)
    return ApiResponse(data=data, message=f"共 {len(data)} 条报表记录")


@router.get("/indicators")
async def list_indicators(
    stock_code: str = Query(DEFAULT_STOCK_CODE),
    limit: int = Query(50, ge=1, le=200),
):
    """获取财务分析指标。"""
    data = get_finance_indicators(stock_code, limit)
    return ApiResponse(data=data, message=f"共 {len(data)} 条指标记录")


@router.post("/refresh")
async def refresh_finance(
    stock_code: str = Query(DEFAULT_STOCK_CODE),
):
    """刷新财务数据（报表 + 指标）。"""
    report_result = collect_finance_reports(stock_code)
    indicator_result = collect_finance_indicators(stock_code)
    return ApiResponse(
        success=report_result.get("success", False) or indicator_result.get("success", False),
        data={"reports": report_result, "indicators": indicator_result},
        message="财务数据刷新完成",
    )
