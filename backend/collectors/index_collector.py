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
    SERPAPI_API_KEYS,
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
    采集 Google Trends 数据 (通过 SerpApi) - 带有防超额轮换机制。
    """
    import requests
    from backend.utils.key_manager import serpapi_manager

    if keywords is None:
        keywords = SERPAPI_TRENDS_KEYWORDS

    conn = _get_conn()
    total_inserted = 0
    results = {}

    if serpapi_manager.is_all_exhausted():
        logger.warning("[SerpApi] 没有任何可用的 API Key，跳过真实请求并生成模拟数据。")
        _generate_mock_serpapi_trends(keywords)
        return {"success": True, "total_inserted": 0, "details": {"mocked": True}}

    for keyword in keywords:
        success_for_keyword = False
        
        while not serpapi_manager.is_all_exhausted() and not success_for_keyword:
            current_key = serpapi_manager.get_current_key()
            
            try:
                logger.info(f"[SerpApi Google Trends] 拉取关键词: {keyword} (Using Key: {current_key[:6]}...)")
                url = "https://serpapi.com/search.json"
                params = {
                    "engine": "google_trends",
                    "q": keyword,
                    "data_type": "TIMESERIES",
                    "api_key": current_key
                }
                res = requests.get(url, params=params, timeout=15)
                data = res.json()
                
                # Check for rate limiting / exhaustion explicitly
                if "error" in data and ("exhausted" in data["error"].lower() or "limit" in data["error"].lower()):
                    logger.warning(f"[SerpApi] Key {current_key[:6]} 遇额度枯竭: {data['error']}。执行轮换。")
                    serpapi_manager.mark_exhausted(current_key)
                    continue # loop back to top and try next key
                elif res.status_code == 429:
                    logger.warning(f"[SerpApi] Key {current_key[:6]} 遭遇 429 高频封锁 HTTP报错。执行轮换。")
                    serpapi_manager.mark_exhausted(current_key)
                    continue
                
                # Normal parse
                if "interest_over_time" in data and "timeline_data" in data["interest_over_time"]:
                    timeline = data["interest_over_time"]["timeline_data"]
                    inserted = 0
                    for item in timeline:
                        date_val = item.get("date")
                        try:
                            if "timestamp" in item:
                                dt = datetime.fromtimestamp(int(item["timestamp"]))
                                date_val = dt.strftime("%Y-%m-%d")
                            else:
                                dt = datetime.strptime(date_val, "%b %d, %Y")
                                date_val = dt.strftime("%Y-%m-%d")
                        except Exception:
                            pass 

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
                    success_for_keyword = True
                else:
                    results[keyword] = {"success": False, "error": data.get("error", "非额度类的未知故障")}
                    break # Usually other error formats, dont burn key blindly

            except Exception as e:
                logger.warning(f"[SerpApi] {keyword} 发生请求异常: {e}")
                results[keyword] = {"success": False, "error": str(e)}
                break # Some network issue, stop trying this keyword for now

    conn.commit()
    conn.close()

    if total_inserted == 0:
        logger.warning("🚨 [SerpApi] 采集完全失败或全局超限，无数据产出，启动后备 Mock...")
        _generate_mock_serpapi_trends(keywords)

    logger.info(f"💾 [SerpApi] 最终写入总数: {total_inserted}")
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

    logger.info(f"📂 [DB Query] 获取舆情数据. Keyword: {keyword}, SQL: {query}, Params: {params}")
    rows = conn.execute(query, params).fetchall()
    conn.close()
    logger.info(f"📈 [DB Query] 返回记录数: {len(rows)}")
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
