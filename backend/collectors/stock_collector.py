"""
股票日线行情采集器。
主要数据源：akshare (stock_hk_daily)
备用数据源：yfinance
输出格式：CSV (date,open,high,low,close,volume)
"""
from typing import Dict, List, Optional

import logging
from datetime import datetime
from pathlib import Path

import pandas as pd

from backend.config import DEFAULT_STOCK_CODE, DEFAULT_YFINANCE_CODE, STOCK_DIR

logger = logging.getLogger(__name__)


def _csv_path(stock_code: str) -> Path:
    """返回某只股票对应的 CSV 文件路径。"""
    return STOCK_DIR / f"{stock_code}_daily.csv"


def _get_last_date(csv_file: Path) -> Optional[str]:
    """读取 CSV 最后一行的 date 字段，用于增量更新。"""
    if not csv_file.exists() or csv_file.stat().st_size == 0:
        return None
    try:
        df = pd.read_csv(csv_file, parse_dates=["date"])
        if df.empty:
            return None
        return df["date"].max().strftime("%Y-%m-%d")
    except Exception as e:
        logger.warning(f"读取已有 CSV 失败: {e}")
        return None


def fetch_daily_akshare(
    stock_code: str = DEFAULT_STOCK_CODE,
    adjust: str = "qfq",
) -> pd.DataFrame:
    """
    通过 akshare 获取港股日线数据。
    返回包含 date/open/high/low/close/volume 的 DataFrame。
    """
    import akshare as ak

    logger.info(f"[akshare] 拉取 {stock_code} 日线数据 (adjust={adjust}) ...")
    raw = ak.stock_hk_daily(symbol=stock_code, adjust=adjust)

    # akshare 返回的列名可能有中英文差异，统一重命名
    col_map = {}
    for c in raw.columns:
        cl = c.lower()
        if "日期" in c or "date" in cl:
            col_map[c] = "date"
        elif "开" in c or "open" in cl:
            col_map[c] = "open"
        elif "高" in c or "high" in cl:
            col_map[c] = "high"
        elif "低" in c or "low" in cl:
            col_map[c] = "low"
        elif "收" in c or "close" in cl:
            col_map[c] = "close"
        elif "量" in c or "volume" in cl:
            col_map[c] = "volume"

    raw = raw.rename(columns=col_map)
    needed = ["date", "open", "high", "low", "close", "volume"]
    for col in needed:
        if col not in raw.columns:
            raise ValueError(f"akshare 返回数据缺少 '{col}' 列，实际列: {list(raw.columns)}")

    df = raw[needed].copy()
    df["date"] = pd.to_datetime(df["date"])
    df = df.sort_values("date").reset_index(drop=True)

    # 确保数值类型
    for col in ["open", "high", "low", "close"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df["volume"] = pd.to_numeric(df["volume"], errors="coerce").fillna(0).astype(int)

    logger.info(f"[akshare] 获取到 {len(df)} 条记录 ({df['date'].min()} ~ {df['date'].max()})")
    return df


def fetch_daily_yfinance(
    yf_code: str = DEFAULT_YFINANCE_CODE,
    period: str = "max",
) -> pd.DataFrame:
    """
    备用方案：通过 yfinance 获取港股日线数据。
    """
    import yfinance as yf

    logger.info(f"[yfinance] 拉取 {yf_code} 日线数据 (period={period}) ...")
    ticker = yf.Ticker(yf_code)
    raw = ticker.history(period=period)

    if raw.empty:
        raise ValueError(f"yfinance 返回空数据: {yf_code}")

    df = raw.reset_index()
    df = df.rename(columns={
        "Date": "date",
        "Open": "open",
        "High": "high",
        "Low": "low",
        "Close": "close",
        "Volume": "volume",
    })
    df = df[["date", "open", "high", "low", "close", "volume"]].copy()
    df["date"] = pd.to_datetime(df["date"]).dt.tz_localize(None)
    df["volume"] = df["volume"].fillna(0).astype(int)
    df = df.sort_values("date").reset_index(drop=True)

    logger.info(f"[yfinance] 获取到 {len(df)} 条记录")
    return df


def collect_stock_daily(
    stock_code: str = DEFAULT_STOCK_CODE,
    yf_code: str = DEFAULT_YFINANCE_CODE,
    force_full: bool = False,
) -> dict:
    """
    主入口：采集日线数据并保存到 CSV。
    支持增量更新（仅追加新数据）。
    返回采集结果摘要。
    """
    csv_file = _csv_path(stock_code)
    last_date = None if force_full else _get_last_date(csv_file)

    # 1. 尝试 akshare
    df = None
    source = "akshare"
    try:
        df = fetch_daily_akshare(stock_code)
    except Exception as e:
        logger.warning(f"akshare 失败: {e}，降级到 yfinance")
        source = "yfinance"
        try:
            df = fetch_daily_yfinance(yf_code)
        except Exception as e2:
            logger.error(f"yfinance 也失败: {e2}")
            return {"success": False, "error": str(e2), "source": source}

    if df is None or df.empty:
        return {"success": False, "error": "未获取到数据", "source": source}

    # 2. 增量过滤
    new_rows = 0
    if last_date and not force_full:
        df = df[df["date"] > pd.Timestamp(last_date)]
        if df.empty:
            return {
                "success": True,
                "message": "数据已是最新，无需更新",
                "new_rows": 0,
                "source": source,
            }

    # 3. 保存 CSV
    df["date"] = df["date"].dt.strftime("%Y-%m-%d")

    if last_date and not force_full and csv_file.exists():
        # 追加模式
        df.to_csv(csv_file, mode="a", header=False, index=False)
        new_rows = len(df)
    else:
        # 全量写入
        df.to_csv(csv_file, index=False)
        new_rows = len(df)

    logger.info(f"✅ 已保存 {new_rows} 条日线记录到 {csv_file}")
    return {
        "success": True,
        "new_rows": new_rows,
        "total_rows": len(pd.read_csv(csv_file)),
        "csv_path": str(csv_file),
        "source": source,
    }


def read_stock_daily(
    stock_code: str = DEFAULT_STOCK_CODE,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    limit: int = 365,
) -> List[dict]:
    """
    从本地 CSV 读取日线数据，支持日期范围筛选。
    """
    csv_file = _csv_path(stock_code)
    if not csv_file.exists():
        return []

    df = pd.read_csv(csv_file, parse_dates=["date"])
    if start_date:
        df = df[df["date"] >= pd.Timestamp(start_date)]
    if end_date:
        df = df[df["date"] <= pd.Timestamp(end_date)]

    df = df.sort_values("date", ascending=True).tail(limit)
    df["date"] = df["date"].dt.strftime("%Y-%m-%d")

    return df.to_dict(orient="records")
