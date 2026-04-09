"""
财务数据采集器。
数据源：akshare 东方财富港股财务接口。
存储：SQLite (popmart.db)
"""
from typing import List, Optional

import logging
import sqlite3
from datetime import datetime
from pathlib import Path

import pandas as pd

from backend.config import DB_PATH, DEFAULT_STOCK_CODE

logger = logging.getLogger(__name__)

# ── SQLite 初始化 ──────────────────────────────────

INIT_SQL = """
CREATE TABLE IF NOT EXISTS finance_reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    stock_code TEXT NOT NULL,
    report_date TEXT NOT NULL,
    report_type TEXT DEFAULT 'annual',
    revenue REAL,
    revenue_yoy REAL,
    net_profit REAL,
    net_profit_yoy REAL,
    gross_margin REAL,
    net_margin REAL,
    roe REAL,
    raw_json TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(stock_code, report_date)
);

CREATE TABLE IF NOT EXISTS finance_indicators (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    stock_code TEXT NOT NULL,
    metric TEXT NOT NULL,
    value REAL,
    period TEXT,
    unit TEXT DEFAULT '',
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS sentiment_index (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    keyword TEXT NOT NULL,
    date TEXT NOT NULL,
    index_value REAL,
    source TEXT DEFAULT 'baidu_index',
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(keyword, date, source)
);
"""


def init_db():
    """初始化 SQLite 数据库表结构。"""
    conn = sqlite3.connect(str(DB_PATH))
    conn.executescript(INIT_SQL)
    conn.close()
    logger.info(f"✅ 数据库已初始化: {DB_PATH}")


def _get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn


# ── 财务数据采集 ──────────────────────────────────

def _safe_float(val) -> Optional[float]:
    """安全转换为 float，处理各种异常值。"""
    if val is None or pd.isna(val):
        return None
    try:
        s = str(val).replace(",", "").replace("%", "").strip()
        if s in ("", "-", "--", "nan"):
            return None
        return float(s)
    except (ValueError, TypeError):
        return None


def collect_finance_reports(stock_code: str = DEFAULT_STOCK_CODE) -> dict:
    """
    采集港股财务报表数据（利润表），提取营收/净利润等核心指标。
    """
    import akshare as ak

    logger.info(f"[akshare] 拉取 {stock_code} 财务报表数据 ...")

    try:
        # 获取利润表 —— 按报告期
        profit_df = ak.stock_financial_hk_report_em(
            stock=stock_code, symbol="利润表", indicator="报告期"
        )
    except Exception as e:
        logger.error(f"获取利润表失败: {e}")
        return {"success": False, "error": str(e)}

    if profit_df is None or profit_df.empty:
        return {"success": False, "error": "利润表数据为空"}

    conn = _get_conn()
    inserted = 0

    for _, row in profit_df.iterrows():
        # 尝试从不同可能的列名中提取数据
        report_date = None
        revenue = None
        net_profit = None

        for col in row.index:
            cl = str(col)
            if "报告期" in cl or "日期" in cl:
                report_date = str(row[col])[:10]
            elif "营业收入" in cl or "营业总收入" in cl:
                revenue = _safe_float(row[col])
            elif cl == "净利润" or "归属" in cl and "净利润" in cl:
                if net_profit is None:  # 优先取归母净利润
                    net_profit = _safe_float(row[col])

        if not report_date:
            continue

        try:
            conn.execute(
                """INSERT OR REPLACE INTO finance_reports
                   (stock_code, report_date, report_type, revenue, net_profit, raw_json)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (stock_code, report_date, "report_period", revenue, net_profit, str(dict(row))),
            )
            inserted += 1
        except Exception as e:
            logger.warning(f"插入财报记录失败 ({report_date}): {e}")

    conn.commit()
    conn.close()

    # 计算同比增速
    _calc_yoy_growth(stock_code)

    logger.info(f"✅ 已保存 {inserted} 条财务报表记录")
    return {"success": True, "inserted": inserted}


def collect_finance_indicators(stock_code: str = DEFAULT_STOCK_CODE) -> dict:
    """
    采集港股主要财务分析指标。
    """
    import akshare as ak

    logger.info(f"[akshare] 拉取 {stock_code} 财务指标数据 ...")

    try:
        indicator_df = ak.stock_financial_hk_analysis_indicator_em(
            symbol=stock_code, indicator="报告期"
        )
    except Exception as e:
        logger.error(f"获取财务指标失败: {e}")
        return {"success": False, "error": str(e)}

    if indicator_df is None or indicator_df.empty:
        return {"success": False, "error": "财务指标数据为空"}

    conn = _get_conn()
    inserted = 0

    for _, row in indicator_df.iterrows():
        period = None
        for col in row.index:
            if "报告期" in str(col) or "日期" in str(col):
                period = str(row[col])[:10]
                break

        if not period:
            continue

        # 提取常见指标
        metrics_map = {
            "毛利率": ("gross_margin", "%"),
            "净利率": ("net_margin", "%"),
            "净资产收益率": ("roe", "%"),
            "每股收益": ("eps", "元"),
            "每股净资产": ("bps", "元"),
            "资产负债率": ("debt_ratio", "%"),
        }

        for col in row.index:
            for keyword, (metric_name, unit) in metrics_map.items():
                if keyword in str(col):
                    val = _safe_float(row[col])
                    if val is not None:
                        try:
                            conn.execute(
                                """INSERT OR REPLACE INTO finance_indicators
                                   (stock_code, metric, value, period, unit)
                                   VALUES (?, ?, ?, ?, ?)""",
                                (stock_code, metric_name, val, period, unit),
                            )
                            inserted += 1
                        except Exception:
                            pass

        # 同时更新 finance_reports 表中的 margin/roe
        gross_margin = None
        net_margin = None
        roe = None
        for col in row.index:
            cl = str(col)
            if "毛利率" in cl:
                gross_margin = _safe_float(row[col])
            elif "净利率" in cl:
                net_margin = _safe_float(row[col])
            elif "净资产收益率" in cl:
                roe = _safe_float(row[col])

        if any(v is not None for v in [gross_margin, net_margin, roe]):
            conn.execute(
                """UPDATE finance_reports
                   SET gross_margin = COALESCE(?, gross_margin),
                       net_margin = COALESCE(?, net_margin),
                       roe = COALESCE(?, roe)
                   WHERE stock_code = ? AND report_date = ?""",
                (gross_margin, net_margin, roe, stock_code, period),
            )

    conn.commit()
    conn.close()

    logger.info(f"✅ 已保存 {inserted} 条财务指标记录")
    return {"success": True, "inserted": inserted}


def _calc_yoy_growth(stock_code: str):
    """计算同比增速(revenue_yoy, net_profit_yoy)。"""
    conn = _get_conn()
    rows = conn.execute(
        """SELECT id, report_date, revenue, net_profit
           FROM finance_reports
           WHERE stock_code = ?
           ORDER BY report_date ASC""",
        (stock_code,),
    ).fetchall()

    for i, row in enumerate(rows):
        if i == 0:
            continue
        prev = rows[i - 1]
        # 简单同比：当前 / 上期 - 1 (需要相隔约一年)
        curr_date = row["report_date"]
        prev_date = prev["report_date"]

        # 寻找一年前的报告
        for j in range(i - 1, -1, -1):
            p = rows[j]
            if curr_date[:4] != p["report_date"][:4] and curr_date[5:] == p["report_date"][5:]:
                rev_yoy = None
                np_yoy = None
                if row["revenue"] and p["revenue"] and p["revenue"] != 0:
                    rev_yoy = round((row["revenue"] / p["revenue"] - 1) * 100, 2)
                if row["net_profit"] and p["net_profit"] and p["net_profit"] != 0:
                    np_yoy = round((row["net_profit"] / p["net_profit"] - 1) * 100, 2)

                conn.execute(
                    """UPDATE finance_reports
                       SET revenue_yoy = ?, net_profit_yoy = ?
                       WHERE id = ?""",
                    (rev_yoy, np_yoy, row["id"]),
                )
                break

    conn.commit()
    conn.close()


# ── 查询接口 ──────────────────────────────────────

def get_finance_reports(stock_code: str = DEFAULT_STOCK_CODE, limit: int = 20) -> List[dict]:
    """获取财务报表列表。"""
    conn = _get_conn()
    rows = conn.execute(
        """SELECT report_date, report_type, revenue, revenue_yoy,
                  net_profit, net_profit_yoy, gross_margin, net_margin, roe
           FROM finance_reports
           WHERE stock_code = ?
           ORDER BY report_date DESC
           LIMIT ?""",
        (stock_code, limit),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_finance_indicators(stock_code: str = DEFAULT_STOCK_CODE, limit: int = 50) -> List[dict]:
    """获取财务指标列表。"""
    conn = _get_conn()
    rows = conn.execute(
        """SELECT metric, value, period, unit
           FROM finance_indicators
           WHERE stock_code = ?
           ORDER BY period DESC, metric ASC
           LIMIT ?""",
        (stock_code, limit),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]
