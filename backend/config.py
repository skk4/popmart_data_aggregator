"""
项目配置：集中管理所有可配置参数。
支持通过环境变量覆盖默认值。
"""
import os
from pathlib import Path
from dotenv import load_dotenv

# 加载 .env 配置文件
load_dotenv()

# ── 路径 ──────────────────────────────────────────
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
STOCK_DIR = DATA_DIR / "stock_daily"
DB_PATH = DATA_DIR / "popmart.db"

# 确保数据目录存在
DATA_DIR.mkdir(parents=True, exist_ok=True)
STOCK_DIR.mkdir(parents=True, exist_ok=True)

# ── 股票默认配置 ──────────────────────────────────
DEFAULT_STOCK_CODE = os.getenv("STOCK_CODE", "09992")       # 港股代码
DEFAULT_STOCK_NAME = os.getenv("STOCK_NAME", "泡泡玛特")
DEFAULT_YFINANCE_CODE = os.getenv("YF_CODE", "9992.HK")     # yfinance 代码格式

# ── API 配置 ──────────────────────────────────────
API_HOST = os.getenv("API_HOST", "0.0.0.0")
API_PORT = int(os.getenv("API_PORT", "8000"))
CORS_ORIGINS = os.getenv("CORS_ORIGINS", "http://localhost:5173,http://localhost:3000").split(",")

# ==========================================
# SerpApi Google Trends 相关配置
# ==========================================
SERPAPI_API_KEY = os.getenv("SERPAPI_API_KEY", "")
SERPAPI_TRENDS_KEYWORDS = os.getenv("SERPAPI_TRENDS_KEYWORDS", "popmart,labubu").split(",")

# ── Twitter / Bird 配置 ──────────────────────────
TWITTER_KEYWORDS = os.getenv("TWITTER_KEYWORDS", "popmart,labubu").split(",")
TWITTER_AUTH_TOKEN = os.getenv("TWITTER_AUTH_TOKEN", "")
TWITTER_CT0 = os.getenv("TWITTER_CT0", "")
BIRD_NODE_PATH = os.getenv("BIRD_NODE_PATH", "$HOME/.nvm/versions/node/v22.22.2/bin")
