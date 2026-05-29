# 🫧 泡泡玛特数据聚合平台

上市公司数据收集聚合平台 — 以泡泡玛特 (09992.HK) 为首个案例

## 🖥️ 界面预览

### 仪表盘 (Dashboard)
![仪表盘](assets/dashboard.png)

### 舆情热度 (Sentiment Trends)
![舆情热度](assets/sentiment.png)

## 📊 功能模块

| 模块 | 说明 | 数据源 |
|------|------|--------|
| 📈 日线行情 | 历史价格走势 + K线图 | akshare / yfinance |
| 🎁 产品日历 | IP 发售/联名/门店事件 | 手动维护 JSON |
| 💰 财务数据 | 营收/利润/毛利率/ROE | akshare 东方财富 |
| 🔄 周期分析 | 618/双11/财报/宏观事件 | 预设 JSON |
| 🔥 舆情热度 | 搜索趋势(百度指数) | akshare / mock |

## 🚀 快速启动

```bash
# 1. 安装 Python 依赖
pip3 install -r backend/requirements.txt

# 2. 启动服务 (后端 + 前端一体化)
cd popmart_data_aggregator
python3 -m uvicorn backend.main:app --reload --port 8000

# 3. 浏览器打开
open http://localhost:8000
```

## 📐 项目结构

```
popmart_data_aggregator/
├── backend/                      # Python FastAPI 后端
│   ├── main.py                   # 应用入口 + 静态文件服务
│   ├── config.py                 # 配置 (环境变量可覆盖)
│   ├── collectors/
│   │   ├── stock_collector.py    # 日线行情采集 (akshare + yfinance)
│   │   ├── finance_collector.py  # 财务数据采集 (东方财富)
│   │   └── index_collector.py    # 百度指数/舆情采集
│   ├── models/
│   │   └── schemas.py            # Pydantic 数据模型
│   ├── routes/
│   │   ├── stock.py              # 行情 API
│   │   ├── product.py            # 产品日历 CRUD API
│   │   ├── finance.py            # 财务数据 API
│   │   └── cycle.py              # 周期 + 舆情 API
│   └── data/                     # 本地数据存储
│       ├── stock_daily/          # 日线 CSV 文件
│       ├── products.json         # 产品发布事件
│       ├── cycles.json           # 周期事件配置
│       └── popmart.db            # SQLite 数据库
├── frontend/                     # 前端 (Vanilla JS + Chart.js)
│   ├── index.html                # 主页面
│   ├── index.css                 # 设计系统 (深色主题)
│   └── app.js                    # 应用逻辑
└── README.md
```

## 🔧 切换到其他上市公司

通过环境变量轻松切换：

```bash
STOCK_CODE=00700 STOCK_NAME=腾讯控股 YF_CODE=0700.HK python3 -m uvicorn backend.main:app --reload
```

## 📡 API 端点

| 方法 | 路径 | 描述 |
|------|------|------|
| GET | `/api/overview` | 仪表盘聚合数据 |
| GET | `/api/stock/daily` | 日线行情 |
| POST | `/api/stock/refresh` | 刷新行情数据 |
| GET | `/api/products` | 产品日历列表 |
| POST | `/api/products` | 新增产品事件 |
| GET | `/api/finance/reports` | 财务报表 |
| POST | `/api/finance/refresh` | 拉取财务数据 |
| GET | `/api/cycles` | 周期事件 |
| GET | `/api/sentiment` | 舆情热度 |
| POST | `/api/sentiment/refresh` | 刷新热度数据 |

## 📝 License

MIT
