"""
财务数据采集器。
数据源：akshare, tushare, yfinance, pywencai (同花顺)。
存储：SQLite (popmart.db)
"""
from typing import List, Optional

import logging
import sqlite3
import time
import re
from datetime import datetime
from pathlib import Path

import pandas as pd

from backend.config import DB_PATH, DEFAULT_STOCK_CODE, TUSHARE_TOKEN
from backend.collectors.hkex_pdf_collector import run_hkex_backup_flow
import os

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
"""


def init_db():
    conn = sqlite3.connect(str(DB_PATH))
    conn.executescript(INIT_SQL)
    conn.close()
    logger.info(f"✅ 数据库已初始化: {DB_PATH}")


def _get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn


# ── 工具函数 ────────────────────────────────────

def _safe_float(val) -> Optional[float]:
    if val is None or pd.isna(val):
        return None
    try:
        s = str(val).replace(",", "").replace("%", "").strip()
        if s in ("", "-", "--", "nan"):
            return None
        return float(s)
    except (ValueError, TypeError):
        return None

def _format_yf_ticker(stock_code: str) -> str:
    if ".HK" in stock_code:
        return stock_code
    clean_code = stock_code.lstrip('0')
    return f"{clean_code}.HK"


# ── 核心采集逻辑 (多源驱动) ───────────────────────────

def collect_finance_reports(stock_code: str = DEFAULT_STOCK_CODE) -> dict:
    """
    分层采集财报：Akshare -> Tushare -> yfinance -> pywencai。
    """
    stats = {"akshare": 0, "tushare": 0, "yfinance": 0, "pywencai": 0, "success": False}
    
    # 1. Akshare
    ak_count = _collect_akshare_reports(stock_code)
    stats["akshare"] = ak_count
    if ak_count > 0: stats["success"] = True

    # 2. Tushare
    if TUSHARE_TOKEN:
        ts_count = _collect_tushare_reports(stock_code)
        stats["tushare"] = ts_count
        if ts_count > 0: stats["success"] = True

    # 3. yfinance
    yf_count = _collect_yfinance_reports(stock_code)
    stats["yfinance"] = yf_count
    if yf_count > 0: stats["success"] = True

    # 4. pywencai
    pwc_count = _collect_pywencai_reports(stock_code)
    stats["pywencai"] = pwc_count
    if pwc_count > 0: stats["success"] = True

    # 5. HKEX PDF (Final Fallback - Official)
    if not stats["success"]:
        logger.info(f"⚡ [Finance] 前序数据源均未获取到最新数据，尝试官方 PDF 备用源...")
        hkex_count = run_hkex_backup_flow(stock_code)
        stats["hkex_pdf"] = hkex_count
        if hkex_count > 0: stats["success"] = True

    # 计算同比增速
    _calc_yoy_growth(stock_code)
    return stats


def collect_finance_indicators(stock_code: str = DEFAULT_STOCK_CODE) -> dict:
    stats = {"akshare": 0, "tushare": 0, "yfinance": 0, "pywencai": 0, "success": False}

    # 1. Akshare
    ak_count = _collect_akshare_indicators(stock_code)
    stats["akshare"] = ak_count
    if ak_count > 0: stats["success"] = True

    # 2. Tushare
    if TUSHARE_TOKEN:
        ts_count = _collect_tushare_indicators(stock_code)
        stats["tushare"] = ts_count
        if ts_count > 0: stats["success"] = True

    # 3. yfinance
    yf_count = _collect_yfinance_indicators(stock_code)
    stats["yfinance"] = yf_count
    if yf_count > 0: stats["success"] = True

    # 4. pywencai
    pwc_count = _collect_pywencai_indicators(stock_code)
    stats["pywencai"] = pwc_count
    if pwc_count > 0: stats["success"] = True

    return stats


# ── 各数据源实现 (省略重复代码以节省空间，保留核心结构) ────────────────

def _collect_akshare_reports(stock_code: str) -> int:
    import akshare as ak
    logger.info(f"🚀 [Akshare] 拉取 {stock_code} 财报...")
    try:
        df = ak.stock_financial_hk_report_em(stock=stock_code, symbol="利润表", indicator="报告期")
        if df is None or df.empty: return 0
        df = df.drop_duplicates(subset=['REPORT_DATE', 'STD_ITEM_NAME'])
        pivoted = df.pivot(index='REPORT_DATE', columns='STD_ITEM_NAME', values='AMOUNT')
        pivoted.index = pd.to_datetime(pivoted.index).strftime('%Y-%m-%d')
        conn = _get_conn()
        inserted = 0
        for report_date, row in pivoted.iterrows():
            revenue = None
            net_profit = None
            for r_kw in ["营业额", "营业收入"]:
                if r_kw in row.index:
                    revenue = _safe_float(row[r_kw])
                    if revenue: break
            for p_kw in ["股东应占溢利", "本公司拥有人应占", "除税后溢利", "经营溢利"]:
                found = False
                for col in row.index:
                    if p_kw in str(col):
                        val = _safe_float(row[col])
                        if val is not None:
                            net_profit = val
                            found = True
                            break
                if found: break
            if report_date:
                conn.execute("INSERT OR REPLACE INTO finance_reports (stock_code, report_date, revenue, net_profit, raw_json) VALUES (?,?,?,?,?)",
                            (stock_code, report_date, revenue, net_profit, str(dict(row))))
                inserted += 1
        conn.commit(); conn.close()
        return inserted
    except Exception as e:
        logger.error(f"❌ [Akshare] 失败: {e}"); return 0

def _collect_akshare_indicators(stock_code: str) -> int:
    import akshare as ak
    logger.info(f"🚀 [Akshare] 拉取 {stock_code} 指标...")
    try:
        df = ak.stock_financial_hk_analysis_indicator_em(symbol=stock_code, indicator="报告期")
        if df is None or df.empty: return 0
        if 'STD_ITEM_NAME' in df.columns:
            df = df.drop_duplicates(subset=['REPORT_DATE', 'STD_ITEM_NAME'])
            pivoted = df.pivot(index='REPORT_DATE', columns='STD_ITEM_NAME', values='AMOUNT')
            pivoted.index = pd.to_datetime(pivoted.index).strftime('%Y-%m-%d')
        else:
            pivoted = df
            if 'REPORT_DATE' in pivoted.columns:
                pivoted.set_index('REPORT_DATE', inplace=True)
                pivoted.index = pd.to_datetime(pivoted.index).strftime('%Y-%m-%d')
        conn = _get_conn()
        inserted = 0
        metrics_map = {"毛利率": "gross_margin", "净利率": "net_margin", "ROE": "roe"}
        for period, row in pivoted.iterrows():
            if not period: continue
            for kw, m_name in metrics_map.items():
                for col in row.index:
                    if kw in str(col):
                        val = _safe_float(row[col])
                        if val is not None:
                            conn.execute(f"UPDATE finance_reports SET {m_name} = ? WHERE stock_code=? AND report_date=?", (val, stock_code, period))
                            inserted += 1
        conn.commit(); conn.close()
        return inserted
    except Exception as e:
        logger.error(f"❌ [Akshare] 指标失败: {e}"); return 0

def _collect_tushare_reports(stock_code: str) -> int:
    import tushare as ts
    ts_code = f"{stock_code}.HK" if ".HK" not in stock_code else stock_code
    logger.info(f"🚀 [Tushare] 拉取 {ts_code} 利润表...")
    try:
        pro = ts.pro_api(TUSHARE_TOKEN)
        df = pro.hk_income(ts_code=ts_code)
        if df is None or df.empty: return 0
        conn = _get_conn()
        inserted = 0
        for _, row in df.iterrows():
            raw_date = str(row.get("end_date", ""))
            if len(raw_date) == 8:
                report_date = f"{raw_date[:4]}-{raw_date[4:6]}-{raw_date[6:]}"
            else: continue
            conn.execute("INSERT OR REPLACE INTO finance_reports (stock_code, report_date, revenue, net_profit, raw_json) VALUES (?,?,?,?,?)",
                        (stock_code, report_date, _safe_float(row.get("revenue")), _safe_float(row.get("n_income")), str(dict(row))))
            inserted += 1
        conn.commit(); conn.close()
        return inserted
    except Exception as e:
        logger.error(f"❌ [Tushare] 失败: {e}"); return 0

def _collect_tushare_indicators(stock_code: str) -> int:
    import tushare as ts
    ts_code = f"{stock_code}.HK" if ".HK" not in stock_code else stock_code
    logger.info(f"🚀 [Tushare] 拉取 {ts_code} 指标...")
    try:
        pro = ts.pro_api(TUSHARE_TOKEN)
        df = pro.hk_fina_indicator(ts_code=ts_code)
        if df is None or df.empty: return 0
        conn = _get_conn()
        inserted = 0
        for _, row in df.iterrows():
            raw_date = str(row.get("end_date", ""))
            if len(raw_date) == 8:
                period = f"{raw_date[:4]}-{raw_date[4:6]}-{raw_date[6:]}"
            else: continue
            mapping = {"roe": "roe", "g_margin": "gross_margin", "n_margin": "net_margin"}
            for ts_f, db_f in mapping.items():
                val = _safe_float(row.get(ts_f))
                if val is not None:
                    conn.execute(f"UPDATE finance_reports SET {db_f} = ? WHERE stock_code=? AND report_date=?", (val, stock_code, period))
                    inserted += 1
        conn.commit(); conn.close()
        return inserted
    except Exception as e:
        logger.error(f"❌ [Tushare] 指标失败: {e}"); return 0

def _collect_yfinance_reports(stock_code: str) -> int:
    import yfinance as yf
    symbol = _format_yf_ticker(stock_code)
    logger.info(f"🚀 [yfinance] 拉取 {symbol} 财报...")
    try:
        ticker = yf.Ticker(symbol)
        df = ticker.income_stmt
        if df is None or df.empty: return 0
        conn = _get_conn()
        inserted = 0
        for col_date in df.columns:
            report_date = col_date.strftime('%Y-%m-%d')
            row = df[col_date]
            revenue = _safe_float(row.get("Total Revenue"))
            net_profit = _safe_float(row.get("Net Income")) or _safe_float(row.get("Net Income Common Stockholders"))
            conn.execute("INSERT OR REPLACE INTO finance_reports (stock_code, report_date, revenue, net_profit, raw_json) VALUES (?,?,?,?,?)",
                        (stock_code, report_date, revenue, net_profit, str(dict(row))))
            inserted += 1
        conn.commit(); conn.close()
        return inserted
    except Exception as e:
        logger.error(f"❌ [yfinance] 失败: {e}"); return 0

def _collect_yfinance_indicators(stock_code: str) -> int:
    import yfinance as yf
    symbol = _format_yf_ticker(stock_code)
    logger.info(f"🚀 [yfinance] 拉取 {symbol} 指标...")
    try:
        ticker = yf.Ticker(symbol)
        info = ticker.info
        if not info: return 0
        conn = _get_conn()
        last_report = conn.execute("SELECT report_date FROM finance_reports WHERE stock_code=? ORDER BY report_date DESC LIMIT 1", (stock_code,)).fetchone()
        if last_report:
            period = last_report["report_date"]
            roe = _safe_float(info.get("returnOnEquity"))
            if roe: roe = roe * 100
            gm = _safe_float(info.get("grossMargins"))
            if gm: gm = gm * 100
            nm = _safe_float(info.get("profitMargins"))
            if nm: nm = nm * 100
            conn.execute("UPDATE finance_reports SET roe = COALESCE(roe, ?), gross_margin = COALESCE(gross_margin, ?), net_margin = COALESCE(net_margin, ?) WHERE stock_code=? AND report_date=?",
                        (roe, gm, nm, stock_code, period))
            conn.commit(); conn.close()
            return 1
        return 0
    except Exception as e:
        logger.error(f"❌ [yfinance] 指标失败: {e}"); return 0


# ── pywencai 实现 ─────────────────────────────────

def _collect_pywencai_reports(stock_code: str) -> int:
    """
    使用问财拉取财报。
    注意：需要 Node.js 环境。
    """
    try:
        import pywencai
        logger.info(f"🚀 [pywencai] 尝试查询: {stock_code} 营业收入 净利润...")
        
        # 验证 node 环境 (pywencai 内部会报错，这里尝试捕获)
        res = pywencai.get(question=f"{stock_code} 2017年到2025年 营业收入 净利润")
        if res is None or (isinstance(res, pd.DataFrame) and res.empty):
            logger.warning("⚠️ [pywencai] 未返回数据，可能是缺少 Node.js 环境或请求被拦截。")
            return 0
        
        # 问财返回的是宽表，每一列可能是 "营业收入(元)[20240630]"
        conn = _get_conn()
        inserted = 0
        
        # 问财通常返回一行（对应一个股票），我们需要解析列名中的日期
        for index, row in res.iterrows():
            # 获取当前行的股票代码进行校验
            row_code = str(row.get('股票代码', row.get('code', '')))
            # 提取纯数字部分进行比较 (如 09992.HK -> 09992)
            clean_row_code = re.sub(r'\D', '', row_code)
            clean_target_code = re.sub(r'\D', '', stock_code)
            
            if clean_row_code != clean_target_code:
                continue
                
            # 获取所有日期
            dates = set()
            for col in res.columns:
                match = re.search(r'(\d{8})', str(col))
                if match:
                    dates.add(match.group(1))
            
            for d_str in dates:
                report_date = f"{d_str[:4]}-{d_str[4:6]}-{d_str[6:]}"
                revenue = None
                net_profit = None
                
                for col in res.columns:
                    if d_str in str(col):
                        if "营业收入" in str(col) or "营业额" in str(col):
                            revenue = _safe_float(row[col])
                        if "净利润" in str(col) or "股东应占溢利" in str(col):
                            net_profit = _safe_float(row[col])
                
                if revenue or net_profit:
                    conn.execute(
                        "INSERT OR REPLACE INTO finance_reports (stock_code, report_date, revenue, net_profit, raw_json) VALUES (?,?,?,?,?)",
                        (stock_code, report_date, revenue, net_profit, str(dict(row)))
                    )
                    inserted += 1
        
        conn.commit()
        conn.close()
        return inserted
    except Exception as e:
        logger.error(f"❌ [pywencai] 采集失败 (通常是因为缺少 Node.js): {e}")
        return 0


def _collect_pywencai_indicators(stock_code: str) -> int:
    try:
        import pywencai
        logger.info(f"🚀 [pywencai] 尝试查询指标: {stock_code} ROE 毛利率 净利率...")
        res = pywencai.get(question=f"{stock_code} 2020年到2025年 ROE 毛利率 净利率")
        if res is None or (isinstance(res, pd.DataFrame) and res.empty): return 0
        
        conn = _get_conn()
        inserted = 0
        for index, row in res.iterrows():
            row_code = str(row.get('股票代码', row.get('code', '')))
            clean_row_code = re.sub(r'\D', '', row_code)
            clean_target_code = re.sub(r'\D', '', stock_code)
            
            if clean_row_code != clean_target_code:
                continue
                
            dates = set()
            for col in res.columns:
                match = re.search(r'(\d{8})', str(col))
                if match: dates.add(match.group(1))
            
            for d_str in dates:
                period = f"{d_str[:4]}-{d_str[4:6]}-{d_str[6:]}"
                roe = None; gm = None; nm = None
                for col in res.columns:
                    if d_str in str(col):
                        if "ROE" in str(col) or "净资产收益率" in str(col): roe = _safe_float(row[col])
                        if "毛利率" in str(col): gm = _safe_float(row[col])
                        if "净利率" in str(col): nm = _safe_float(row[col])
                
                conn.execute(
                    "UPDATE finance_reports SET roe = COALESCE(roe, ?), gross_margin = COALESCE(gross_margin, ?), net_margin = COALESCE(net_margin, ?) WHERE stock_code=? AND report_date=?",
                    (roe, gm, nm, stock_code, period)
                )
                inserted += 1
        conn.commit(); conn.close()
        return inserted
    except Exception as e:
        logger.error(f"❌ [pywencai] 指标采集失败: {e}")
        return 0


# ── 数据分析与查询接口 ──────────────────────────────────

def _calc_yoy_growth(stock_code: str):
    conn = _get_conn()
    rows = conn.execute("SELECT id, report_date, revenue, net_profit FROM finance_reports WHERE stock_code = ? ORDER BY report_date ASC", (stock_code,)).fetchall()
    for i, row in enumerate(rows):
        if i == 0: continue
        curr_date = row["report_date"]
        for j in range(i - 1, -1, -1):
            p = rows[j]
            if curr_date[:4] != p["report_date"][:4] and curr_date[5:] == p["report_date"][5:]:
                rev_yoy = round((row["revenue"] / p["revenue"] - 1) * 100, 2) if row["revenue"] and p["revenue"] else None
                np_yoy = round((row["net_profit"] / p["net_profit"] - 1) * 100, 2) if row["net_profit"] and p["net_profit"] else None
                conn.execute("UPDATE finance_reports SET revenue_yoy = ?, net_profit_yoy = ? WHERE id = ?", (rev_yoy, np_yoy, row["id"]))
                break
    conn.commit(); conn.close()

def get_finance_reports(stock_code: str = DEFAULT_STOCK_CODE, limit: int = 20) -> List[dict]:
    conn = _get_conn()
    rows = conn.execute("SELECT * FROM finance_reports WHERE stock_code = ? ORDER BY report_date DESC LIMIT ?", (stock_code, limit)).fetchall()
    conn.close(); return [dict(r) for r in rows]

def get_finance_indicators(stock_code: str = DEFAULT_STOCK_CODE, limit: int = 50) -> List[dict]:
    conn = _get_conn()
    rows = conn.execute("SELECT metric, value, period, unit FROM finance_indicators WHERE stock_code = ? ORDER BY period DESC, metric ASC LIMIT ?", (stock_code, limit)).fetchall()
    conn.close(); return [dict(r) for r in rows]
