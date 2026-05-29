"""
周期分析 + 舆情热度 API 路由。
"""
from typing import List, Optional

import json

from fastapi import APIRouter, Query
from typing import Optional

from backend.collectors.index_collector import (
    collect_serpapi_trends,
    collect_twitter_sentiment,
    get_sentiment_data,
)
from backend.collectors.apify_collector import collect_apify_social

from backend.config import DATA_DIR
from backend.models.schemas import ApiResponse

router = APIRouter(prefix="/api", tags=["Cycles & Sentiment"])

CYCLES_FILE = DATA_DIR / "cycles.json"


def _read_cycles() -> List[dict]:
    if not CYCLES_FILE.exists():
        return []
    with open(CYCLES_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


@router.get("/cycles")
async def list_cycles(category: Optional[str] = None):
    """获取周期事件列表。"""
    cycles = _read_cycles()
    if category:
        cycles = [c for c in cycles if c.get("category") == category]
    return ApiResponse(data=cycles, message=f"共 {len(cycles)} 个周期事件")


@router.get("/sentiment")
async def get_sentiment(
    keyword: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    limit: int = Query(5000, ge=1, le=10000),
):
    """获取舆情热度数据。"""
    data = get_sentiment_data(keyword, start_date, end_date, limit)
    return ApiResponse(data=data, message=f"共 {len(data)} 条热度记录")


@router.post("/sentiment/refresh")
async def refresh_sentiment():
    """刷新舆情热度数据。"""
    serpapi_result = collect_serpapi_trends()
    twitter_result = collect_twitter_sentiment()
    apify_result = collect_apify_social()
    return ApiResponse(
        success=True,
        data={
            "search_trends": serpapi_result,
            "twitter": twitter_result,
            "apify": apify_result,
        },
        message="热度数据刷新完成 (搜索趋势 + X/Twitter + TikTok/IG/FB)",
    )
