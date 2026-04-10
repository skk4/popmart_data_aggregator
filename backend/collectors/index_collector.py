"""
百度指数采集器 — 作为社交媒体热度的合规代理指标。
数据源：akshare 百度指数接口。
存储：SQLite (popmart.db → sentiment_index 表)
"""
from typing import Dict, List, Optional

import logging
import json
import sqlite3
import subprocess
from datetime import datetime, timedelta

import pandas as pd

from backend.config import (
    SERPAPI_API_KEY,
    SERPAPI_TRENDS_KEYWORDS,
    DB_PATH,
    DEFAULT_STOCK_CODE,
    TWITTER_KEYWORDS,
    TWITTER_AUTH_TOKEN,
    TWITTER_CT0,
    BIRD_NODE_PATH,
)

logger = logging.getLogger(__name__)


def _get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn


def collect_serpapi_trends(
    keywords: Optional[List[str]] = None,
) -> dict:
    """
    采集 Google Trends 数据 (通过 SerpApi)。
    """
    import requests

    if keywords is None:
        keywords = SERPAPI_TRENDS_KEYWORDS

    conn = _get_conn()
    total_inserted = 0
    results = {}

    if not SERPAPI_API_KEY:
        logger.warning("[SerpApi] 未配置 SERPAPI_API_KEY，跳过真实请求并生成模拟数据。")
        _generate_mock_serpapi_trends(keywords)
        return {"success": True, "total_inserted": 0, "details": {"mocked": True}}

    for keyword in keywords:
        try:
            logger.info(f"[SerpApi Google Trends] 拉取关键词: {keyword}")
            url = "https://serpapi.com/search.json"
            params = {
                "engine": "google_trends",
                "q": keyword,
                "data_type": "TIMESERIES",
                "api_key": SERPAPI_API_KEY
            }
            res = requests.get(url, params=params, timeout=15)
            data = res.json()

            if "interest_over_time" in data and "timeline_data" in data["interest_over_time"]:
                timeline = data["interest_over_time"]["timeline_data"]
                inserted = 0
                for item in timeline:
                    # timestamp usually looks like a normal unix timestamp or date string in payload
                    # example extracted_value: 75
                    date_val = item.get("date")
                    try:
                        # SerpApi Google Trends date logic: sometimes 'Nov 14, 2023', sometimes '1700000000'
                        if "timestamp" in item:
                            dt = datetime.fromtimestamp(int(item["timestamp"]))
                            date_val = dt.strftime("%Y-%m-%d")
                        else:
                            # Try parsing string "Jan 4, 2026"
                            dt = datetime.strptime(date_val, "%b %d, %Y")
                            date_val = dt.strftime("%Y-%m-%d")
                    except Exception:
                        pass # keep what it is or it will be skipped

                    values = item.get("values", [])
                    if not values: continue
                    index_val = float(values[0].get("extracted_value", 0))

                    try:
                        conn.execute(
                            """INSERT OR REPLACE INTO sentiment_index
                               (keyword, date, index_value, source)
                               VALUES (?, ?, ?, 'google_trends')""",
                            (keyword, date_val, index_val),
                        )
                        inserted += 1
                    except Exception:
                        pass
                total_inserted += inserted
                results[keyword] = {"success": True, "inserted": inserted}
            else:
                results[keyword] = {"success": False, "error": data.get("error", "未知错误")}
                
        except Exception as e:
            logger.warning(f"[SerpApi] {keyword} 获取失败: {e}")
            results[keyword] = {"success": False, "error": str(e)}

    conn.commit()
    conn.close()

    if total_inserted == 0:
        logger.info("SerpApi 采集失败或为空，启用后备 Mock...")
        _generate_mock_serpapi_trends(keywords)

    return {"success": True, "total_inserted": total_inserted, "details": results}


def _generate_mock_serpapi_trends(keywords: List[str], days: int = 180):
    """生成模拟的 Google Trends 数据，用于前端演示。"""
    import random

    conn = _get_conn()
    base_date = datetime.now()

    for keyword in keywords:
        base_value = random.randint(30, 80)
        for i in range(days):
            date_val = (base_date - timedelta(days=days - i)).strftime("%Y-%m-%d")
            
            # Google Trends 是 0-100 的刻度
            noise = random.randint(-10, 10)
            index_val = max(0, min(100, base_value + noise))
            
            # 周末降频
            if (base_date - timedelta(days=days - i)).weekday() >= 5:
                index_val = int(index_val * 0.7)

            try:
                conn.execute(
                    """INSERT OR REPLACE INTO sentiment_index
                       (keyword, date, index_value, source)
                       VALUES (?, ?, ?, 'mock_google_trends')""",
                    (keyword, date_val, index_val),
                )
            except Exception:
                pass

    conn.commit()
    conn.close()



def get_sentiment_data(
    keyword: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    limit: int = 365,
) -> List[dict]:
    """查询热度数据。"""
    conn = _get_conn()

    query = "SELECT keyword, date, index_value, source FROM sentiment_index WHERE 1=1"
    params: list = []

    if keyword:
        query += " AND keyword = ?"
        params.append(keyword)
    if start_date:
        query += " AND date >= ?"
        params.append(start_date)
    if end_date:
        query += " AND date <= ?"
        params.append(end_date)

    query += " ORDER BY date DESC LIMIT ?"
    params.append(limit)

    rows = conn.execute(query, params).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def collect_twitter_sentiment(
    keywords: Optional[List[str]] = None,
    limit: int = 100,
) -> dict:
    """
    采集 X (Twitter) 搜索热度。
    利用 x-bird (bird) CLI 读取 Twitter 搜索数据。由于接口常被限流，
    若失败则自动回退至获取模拟数据。
    """
    if keywords is None:
        keywords = TWITTER_KEYWORDS

    conn = _get_conn()
    total_inserted = 0
    results = {}

    for keyword in keywords:
        try:
            logger.info(f"[Twitter指数] 拉取关键词: {keyword}")
            
            import os
            # 设置独立的环境变量注入 Token
            env = os.environ.copy()
            if TWITTER_AUTH_TOKEN:
                env["AUTH_TOKEN"] = TWITTER_AUTH_TOKEN
            if TWITTER_CT0:
                env["CT0"] = TWITTER_CT0
                
            # 动态使用环境变量配置好的 Node 版本和查询参数
            cmd = f'export PATH="{BIRD_NODE_PATH}:$PATH" && bird search "{keyword}" -n {limit} --json'
            output = subprocess.check_output(cmd, shell=True, text=True, stderr=subprocess.DEVNULL, env=env)
            
            # bird --json 可能输出单个大 JSON 数组
            daily_stats = {}
            try:
                tweets = json.loads(output)
                if not isinstance(tweets, list):
                    tweets = [tweets]
            except Exception as e:
                logger.error(f"[Twitter指数] JSON解析失败: {e}")
                tweets = []

            for tweet in tweets:
                try:
                    # 新版 bird 标准格式
                    if 'likeCount' in tweet or 'replyCount' in tweet:
                        fav = tweet.get('likeCount', 0)
                        rt = tweet.get('retweetCount', 0)
                        reply = tweet.get('replyCount', 0)
                        created_at = tweet.get('createdAt')
                    # 旧版/深层结构 fallback
                    elif 'legacy' in tweet:
                        fav = tweet['legacy'].get('favorite_count', 0)
                        rt = tweet['legacy'].get('retweet_count', 0)
                        reply = tweet['legacy'].get('reply_count', 0)
                        created_at = tweet['legacy'].get('created_at')
                    else:
                        continue
                        
                    if created_at:
                        try:
                            dt = datetime.strptime(created_at, "%a %b %d %H:%M:%S %z %Y")
                            current_date = dt.strftime("%Y-%m-%d")
                        except:
                            current_date = datetime.now().strftime("%Y-%m-%d")
                    else:
                        current_date = datetime.now().strftime("%Y-%m-%d")

                    score = 10 + fav + rt * 2 + reply * 3
                    daily_stats[current_date] = daily_stats.get(current_date, 0) + score
                except Exception:
                    continue
            
            inserted = 0
            if daily_stats:
                for date_val, score in daily_stats.items():
                    conn.execute(
                        """INSERT OR REPLACE INTO sentiment_index
                           (keyword, date, index_value, source)
                           VALUES (?, ?, ?, 'twitter(bird)')""",
                        (keyword, date_val, score),
                    )
                    inserted += 1
                total_inserted += inserted
                results[keyword] = {"success": True, "inserted": inserted}
            else:
                results[keyword] = {"success": False, "error": "未能解析到有效推文数据"}
                
        except Exception as e:
            logger.warning(f"[Twitter指数] {keyword} 获取失败，将使用 Mock 代替: {e}")
            results[keyword] = {"success": False, "error": str(e)}

    conn.commit()
    conn.close()

    if total_inserted == 0:
        logger.info("Twitter 指数全部获取失败，生成模拟 X(Twitter) 热度数据 ...")
        _generate_mock_twitter_sentiment(keywords, 180)

    return {"success": True, "total_inserted": total_inserted, "details": results}


def _generate_mock_twitter_sentiment(keywords: List[str], days: int = 180):
    """生成模拟的 Twitter 热度数据"""
    import random
    conn = _get_conn()
    base_date = datetime.now()

    for keyword in keywords:
        base_value = random.randint(1000, 5000)
        for i in range(days):
            date_val = (base_date - timedelta(days=days - i)).strftime("%Y-%m-%d")
            noise = random.gauss(0, base_value * 0.25)
            
            month_day = date_val[5:]
            promo_factor = 1.0
            # 假定海外黑五/圣诞高峰
            if month_day >= "11-20" and month_day <= "11-30":
                promo_factor = 3.0
            elif month_day >= "12-15" and month_day <= "12-25":
                promo_factor = 2.5

            value = max(0, (base_value + noise) * promo_factor)
            try:
                conn.execute(
                    """INSERT OR REPLACE INTO sentiment_index
                       (keyword, date, index_value, source)
                       VALUES (?, ?, ?, 'mock_twitter')""",
                    (keyword, date_val, round(value, 1)),
                )
            except Exception:
                pass

    conn.commit()
    conn.close()
    logger.info(f"✅ 已生成 {len(keywords)} 个关键词的模拟 Twitter 热度数据")
