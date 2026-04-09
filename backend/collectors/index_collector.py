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
    BAIDU_INDEX_KEYWORDS,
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


def collect_baidu_index(
    keywords: Optional[List[str]] = None,
    days: int = 180,
) -> dict:
    """
    采集百度搜索指数数据。
    注意：akshare 的百度指数接口可能需要登录 cookie，
    若获取失败会返回模拟数据以便前端展示。
    """
    import akshare as ak

    if keywords is None:
        keywords = BAIDU_INDEX_KEYWORDS

    end_date = datetime.now().strftime("%Y-%m-%d")
    start_date = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")

    conn = _get_conn()
    total_inserted = 0
    results = {}

    for keyword in keywords:
        try:
            logger.info(f"[百度指数] 拉取关键词: {keyword} ({start_date} ~ {end_date})")
            df = ak.baidu_search_index(
                word=keyword,
                start_date=start_date.replace("-", ""),
                end_date=end_date.replace("-", ""),
            )

            if df is not None and not df.empty:
                inserted = 0
                for _, row in df.iterrows():
                    date_val = str(row.iloc[0])[:10]
                    index_val = float(row.iloc[1]) if pd.notna(row.iloc[1]) else 0
                    try:
                        conn.execute(
                            """INSERT OR REPLACE INTO sentiment_index
                               (keyword, date, index_value, source)
                               VALUES (?, ?, ?, 'baidu_index')""",
                            (keyword, date_val, index_val),
                        )
                        inserted += 1
                    except Exception:
                        pass
                total_inserted += inserted
                results[keyword] = {"success": True, "inserted": inserted}
            else:
                results[keyword] = {"success": False, "error": "返回空数据"}

        except Exception as e:
            logger.warning(f"[百度指数] {keyword} 获取失败: {e}")
            results[keyword] = {"success": False, "error": str(e)}

    conn.commit()
    conn.close()

    if total_inserted == 0:
        # 若全部失败，生成模拟数据以便前端开发
        logger.info("百度指数全部获取失败，生成模拟热度数据 ...")
        _generate_mock_sentiment(keywords, days)

    return {"success": True, "total_inserted": total_inserted, "details": results}


def _generate_mock_sentiment(keywords: List[str], days: int = 180):
    """生成模拟的热度数据，用于前端开发调试。"""
    import random

    conn = _get_conn()
    base_date = datetime.now()

    for keyword in keywords:
        base_value = random.randint(500, 3000)
        for i in range(days):
            date_val = (base_date - timedelta(days=days - i)).strftime("%Y-%m-%d")
            # 模拟波动 + 周末低谷 + 节假日高峰
            day_of_week = (base_date - timedelta(days=days - i)).weekday()
            weekend_factor = 0.6 if day_of_week >= 5 else 1.0
            noise = random.gauss(0, base_value * 0.15)
            # 双11、618 高峰
            month_day = date_val[5:]
            promo_factor = 1.0
            if month_day >= "11-01" and month_day <= "11-11":
                promo_factor = 2.5
            elif month_day >= "06-01" and month_day <= "06-18":
                promo_factor = 2.0

            value = max(0, (base_value + noise) * weekend_factor * promo_factor)

            try:
                conn.execute(
                    """INSERT OR REPLACE INTO sentiment_index
                       (keyword, date, index_value, source)
                       VALUES (?, ?, ?, 'mock')""",
                    (keyword, date_val, round(value, 1)),
                )
            except Exception:
                pass

    conn.commit()
    conn.close()
    logger.info(f"✅ 已生成 {len(keywords)} 个关键词的模拟热度数据")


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
