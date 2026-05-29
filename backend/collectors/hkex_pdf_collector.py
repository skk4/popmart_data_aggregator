"""
HKEX PDF 报告采集器。
逻辑：
1. 使用 SerpApi 搜索最新的官方 PDF 链接。
2. 调用 Apify OCR Actor 提取结构化财务数据。
3. 将数据标准化并存入 SQLite。
"""
import logging
import requests
import json
import re
from datetime import datetime
from typing import Optional, Dict

from backend.config import DB_PATH, HKEX_STOCK_CODE, OCR_ACTOR_ID
from backend.utils.key_manager import serpapi_manager, apify_manager

logger = logging.getLogger(__name__)

def _get_conn():
    import sqlite3
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn

def get_latest_hkex_url(stock_code: str) -> Optional[str]:
    """
    通过 SerpApi 搜索 hkexnews.hk 获取最新的年报或业绩公告 PDF 链接。
    """
    token = serpapi_manager.get_current_key()
    if not token:
        logger.warning("⚠️ [HKEX PDF] 缺少 SerpApi Key，无法搜索 PDF")
        return None

    # 扩充关键词，包含“业绩公告”以确保能抓到最新的 2025 财务数据
    query = f'site:hkexnews.hk "{stock_code}" ("Annual Report" OR "Annual Results" OR "业绩公告") filetype:pdf'
    url = "https://serpapi.com/search"
    params = {
        "q": query,
        "engine": "google",
        "api_key": token,
        "num": 5
    }

    try:
        logger.info(f"🔍 [HKEX PDF] 正在搜索: {query}")
        res = requests.get(url, params=params, timeout=30)
        data = res.json()
        
        if "error" in data:
            logger.error(f"❌ [SerpApi] 错误: {data['error']}")
            return None

        results = data.get("organic_results", [])
        for r in results:
            link = r.get("link", "")
            title = r.get("title", "").upper()
            # 优先选择包含 2025 的链接（如果是当前目标）
            if link.endswith(".pdf") and "hkexnews.hk" in link:
                logger.info(f"✅ [HKEX PDF] 发现链接: {link} (Title: {title})")
                return link
                
        logger.warning("⚠️ [HKEX PDF] 未发现匹配的 PDF 链接")
        return None
    except Exception as e:
        logger.error(f"❌ [HKEX PDF] 搜索异常: {e}")
        return None

def extract_finance_from_pdf(pdf_url: str) -> Optional[Dict]:
    """
    使用 apify/website-content-crawler 解析 PDF。
    该 Actor 具有极强的反爬绕过能力（基于 Playwright 渲染）。
    """
    token = apify_manager.get_current_key()
    if not token:
        logger.warning("⚠️ [HKEX PDF] 缺少 Apify Token")
        return None

    # Actor 输入：仅抓取当前 PDF，并保存为 Markdown
    input_data = {
        "startUrls": [{"url": pdf_url}],
        "maxCrawlPages": 1,
        "maxCrawlDepth": 0,
        "saveMarkdown": True,
        "crawlerType": "playwright:firefox" # 使用 Firefox 浏览器以提高成功率
    }

    # API 调用
    actor_id = "apify/website-content-crawler"
    actor_id_api = actor_id.replace("/", "~")
    url = f"https://api.apify.com/v2/acts/{actor_id_api}/runs"
    params = {"token": token, "waitForFinish": 180}

    try:
        logger.info(f"🧠 [HKEX PDF] 正在通过 Website Content Crawler 解析 PDF (Actor: {actor_id})...")
        res = requests.post(url, json=input_data, params=params, timeout=210)
        
        if res.status_code not in [200, 201]:
            logger.error(f"❌ [Apify] Actor 启动失败 ({res.status_code}): {res.text}")
            return None

        run_data = res.json().get("data", {})
        dataset_id = run_data.get("defaultDatasetId")
        if not dataset_id:
            return None

        # 获取结果
        items_url = f"https://api.apify.com/v2/datasets/{dataset_id}/items"
        items_res = requests.get(items_url, params={"token": token}, timeout=30)
        items = items_res.json()
        
        if not items:
            return None

        # 获取 Markdown 内容
        markdown_text = ""
        for item in items:
            markdown_text += item.get("markdown", "") + "\n"
        
        if not markdown_text.strip():
            logger.warning("⚠️ [HKEX PDF] 提取到的 Markdown 文本为空")
            return None

        logger.info(f"📝 [HKEX PDF] Markdown 提取成功，长度: {len(markdown_text)}")
        
        # 结构化解析
        result = _parse_structured_data(markdown_text)
        if result:
            logger.info(f"✅ [HKEX PDF] 解析成功: {result}")
            return result
        else:
            logger.warning("⚠️ [HKEX PDF] 解析失败，未找到财务关键数据")
            return None
            
    except Exception as e:
        logger.error(f"❌ [HKEX PDF] 解析异常: {e}")
        return None

def _parse_structured_data(text: str) -> Optional[Dict]:
    """
    从文本中正则提取财务数据。
    """
    data = {"report_date": None, "revenue": None, "net_profit": None}
    
    # 提取日期 (例如: 2025年12月31日)
    date_match = re.search(r'(\d{4})年12月31日', text)
    if date_match:
        data["report_date"] = f"{date_match.group(1)}-12-31"
    else:
        # 尝试英文版 (31 December 2025)
        date_en_match = re.search(r'31 December (\d{4})', text, re.I)
        if date_en_match:
            data["report_date"] = f"{date_en_match.group(1)}-12-31"

    # 提取营收 (匹配: 收入 ... 人民币 ... 百万元/千元)
    # 泡泡玛特 2025 营收约为 371.2 亿 (37,120 百万 或 37,120,052 千元)
    # 通用营收匹配逻辑
    # 1. 寻找 "收入" 或 "Revenue" 关键字
    # 2. 寻找紧随其后的数字
    # 3. 考虑单位
    
    # 寻找收入表行
    lines = text.split('\n')
    for i, line in enumerate(lines):
        if re.search(r'(收入|Revenue)', line, re.I):
            # 尝试在当前行或下一行找数字
            search_scope = line + (lines[i+1] if i+1 < len(lines) else "")
            # 寻找数字格式 37,120,052 或 37,120.0
            num_match = re.search(r'(\d{1,3}(?:,\d{3})*(?:\.\d+)?)', search_scope)
            if num_match:
                val = float(num_match.group(1).replace(",", ""))
                # 单位转换：如果是 3700w+) 说明单位是千元
                if val > 1000000:
                    data["revenue"] = val / 1000.0 # 转为百万
                else:
                    data["revenue"] = val
                break

    # 提取利润 (本公司拥有人应占利润 / Profit attributable to owners)
    for i, line in enumerate(lines):
        if re.search(r'(拥有人应占利润|attributable to owners)', line, re.I):
            search_scope = line + (lines[i+1] if i+1 < len(lines) else "")
            num_match = re.search(r'(\d{1,3}(?:,\d{3})*(?:\.\d+)?)', search_scope)
            if num_match:
                val = float(num_match.group(1).replace(",", ""))
                if val > 1000000:
                    data["net_profit"] = val / 1000.0
                else:
                    data["net_profit"] = val
                break
            
    return data if data["report_date"] and data["revenue"] else None

def save_hkex_finance(stock_code: str, data: Dict):
    """
    将解析出的结构化数据存入数据库。
    """
    if not data or not data.get("report_date"):
        return

    conn = _get_conn()
    try:
        # 清理日期格式
        report_date = str(data["report_date"])
        if not re.match(r'\d{4}-\d{2}-\d{2}', report_date):
            logger.warning(f"⚠️ [HKEX PDF] 无效日期格式: {report_date}")
            return

        # 写入 finance_reports
        conn.execute(
            """INSERT OR REPLACE INTO finance_reports 
               (stock_code, report_date, revenue, net_profit, gross_margin, net_margin, roe, raw_json) 
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                stock_code, 
                report_date,
                data.get("revenue"),
                data.get("net_profit"),
                data.get("gross_margin"),
                data.get("net_margin"),
                data.get("roe"),
                json.dumps(data)
            )
        )
        conn.commit()
        logger.info(f"💾 [HKEX PDF] 已同步 {stock_code} {report_date} 官方数据")
    except Exception as e:
        logger.error(f"❌ [HKEX PDF] 入库失败: {e}")
    finally:
        conn.close()

def run_hkex_backup_flow(stock_code: str = HKEX_STOCK_CODE):
    """
    完整流程：搜寻 -> 提取 -> 存入
    """
    logger.info(f"🏁 [HKEX PDF] 启动备份流水线 (Stock: {stock_code})...")
    
    # 1. 获取 URL
    pdf_url = get_latest_hkex_url(stock_code)
    if not pdf_url:
        return 0
        
    # 2. 提取数据
    extracted = extract_finance_from_pdf(pdf_url)
    if not extracted:
        return 0
        
    # 3. 存储
    save_hkex_finance(stock_code, extracted)
    return 1

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    run_hkex_backup_flow()
