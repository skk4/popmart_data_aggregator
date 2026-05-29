/**
 * 泡泡玛特数据聚合平台 — 前端应用逻辑
 * Vanilla JS + Chart.js
 */

// ── Config ────────────────────────────────────────
const API_BASE = '/api';

// ── State ─────────────────────────────────────────
const state = {
    currentPage: 'dashboard',
    stockData: [],
    products: [],
    cycles: [],
    financeReports: [],
    sentimentData: [],
    charts: {},
};

// ── API Layer ─────────────────────────────────────
async function api(path, options = {}) {
    try {
        const res = await fetch(`${API_BASE}${path}`, {
            headers: { 'Content-Type': 'application/json' },
            ...options,
        });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return await res.json();
    } catch (e) {
        console.error(`API Error [${path}]:`, e);
        return null;
    }
}

// ── Trading Day Utility ──────────────────────────────
/**
 * Given a date string (YYYY-MM-DD) and a sorted array of trading-day date
 * strings, return the same date if it is already a trading day, otherwise
 * return the nearest NEXT trading day. Falls back to the original date if no
 * future trading day exists in the array.
 */
function getNextTradingDate(dateStr, tradingDays) {
    if (!tradingDays || tradingDays.length === 0) return dateStr;
    if (tradingDays.includes(dateStr)) return dateStr;
    // Find the first trading day that is strictly after the event date
    const next = tradingDays.find(d => d > dateStr);
    return next || dateStr;
}

// ── Navigation ────────────────────────────────────
function initNavigation() {
    document.querySelectorAll('.nav-item').forEach(item => {
        item.addEventListener('click', (e) => {
            e.preventDefault();
            const page = item.dataset.page;
            navigateTo(page);
        });
    });

    // Mobile menu toggle
    const toggle = document.getElementById('menu-toggle');
    const sidebar = document.getElementById('sidebar');
    if (toggle) {
        toggle.addEventListener('click', () => sidebar.classList.toggle('open'));
    }
}

function navigateTo(page) {
    state.currentPage = page;

    // Update nav active state
    document.querySelectorAll('.nav-item').forEach(n => n.classList.remove('active'));
    const active = document.querySelector(`[data-page="${page}"]`);
    if (active) active.classList.add('active');

    // Show page
    document.querySelectorAll('.page').forEach(p => p.classList.remove('active'));
    const pageEl = document.getElementById(`page-${page}`);
    if (pageEl) pageEl.classList.add('active');

    // Update title
    const titles = {
        dashboard: '仪表盘',
        stock: '行情数据',
        products: '产品日历',
        finance: '财务数据',
        cycles: '周期分析',
        sentiment: '舆情热度',
    };
    document.getElementById('page-title').textContent = titles[page] || page;

    // Load page data
    loadPageData(page);

    // Close mobile sidebar
    document.getElementById('sidebar').classList.remove('open');
}

async function loadPageData(page) {
    switch (page) {
        case 'dashboard': await loadDashboard(); break;
        case 'stock': await loadStockPage(); break;
        case 'products': await loadProducts(); break;
        case 'finance': await loadFinance(); break;
        case 'cycles': await loadCycles(); break;
        case 'sentiment': await loadSentiment(); break;
    }
}

// ── Dashboard ─────────────────────────────────────
async function loadDashboard() {
    // Load ALL stock history (up to backend 3000 limit) so all product event annotations are visible
    const stockRes = await api('/stock/daily?limit=3000');
    if (stockRes && stockRes.data) {
        state.stockData = stockRes.data;
        updatePriceDisplay();
        // Don't render chart yet — wait for products so annotations show up
    }

    // Load overview
    const overviewRes = await api('/overview');
    if (overviewRes && overviewRes.data) {
        const d = overviewRes.data;
        document.getElementById('stat-trading-days').textContent = d.total_trading_days || '--';
        document.getElementById('stat-cycle-events').textContent = '14';

        if (d.latest_finance && d.latest_finance.revenue) {
            const rev = d.latest_finance.revenue;
            document.getElementById('stat-latest-revenue').textContent =
                rev > 1e8 ? (rev / 1e8).toFixed(1) + '亿' : (rev / 1e4).toFixed(0) + '万';
            
            // Add date label to the revenue stat
            const dateLabel = document.querySelector('#stat-latest-revenue').parentElement.querySelector('.stat-label');
            if (dateLabel) {
                dateLabel.innerHTML = `最近营收 <small style="opacity: 0.7; font-size: 0.8em;">(${d.latest_finance.report_date})</small>`;
            }
        }
    }

    // Load products first, then render chart so annotations are included
    const prodRes = await api('/products');
    if (prodRes && prodRes.data) {
        state.products = prodRes.data;
        document.getElementById('stat-product-events').textContent = state.products.length;
        renderUpcomingEvents(state.products.slice(0, 6));
    }

    // Now render chart with products already in state
    if (state.stockData.length > 0) {
        renderMainChart(state.stockData);
    }

    // Load cycles
    const cycleRes = await api('/cycles');
    if (cycleRes && cycleRes.data) {
        state.cycles = cycleRes.data;
        renderCycleTimeline(state.cycles.slice(0, 6));
    }
}

function updatePriceDisplay() {
    if (state.stockData.length === 0) return;
    const last = state.stockData[state.stockData.length - 1];
    const priceEl = document.getElementById('latest-price');
    const changeEl = document.getElementById('price-change');

    priceEl.textContent = 'HK$' + parseFloat(last.close).toFixed(2);

    if (state.stockData.length >= 2) {
        const prev = state.stockData[state.stockData.length - 2];
        const pct = ((last.close / prev.close - 1) * 100).toFixed(2);
        changeEl.textContent = (pct >= 0 ? '+' : '') + pct + '%';
        changeEl.className = 'price-change ' + (pct >= 0 ? 'up' : 'down');
    }
}

// ── Charts ────────────────────────────────────────
const chartColors = {
    purple: 'rgba(168, 85, 247, 1)',
    purpleFill: 'rgba(168, 85, 247, 0.08)',
    cyan: 'rgba(34, 211, 238, 1)',
    cyanFill: 'rgba(34, 211, 238, 0.08)',
    pink: 'rgba(236, 72, 153, 1)',
    green: 'rgba(52, 211, 153, 1)',
    amber: 'rgba(251, 191, 36, 1)',
    blue: 'rgba(59, 130, 246, 1)',
    gray: 'rgba(156, 163, 175, 1)',
    red: 'rgba(239, 68, 68, 1)',
    grid: 'rgba(148, 163, 184, 0.06)',
    gridBorder: 'rgba(148, 163, 184, 0.1)',
    text: 'rgba(148, 163, 184, 0.6)',
};

const defaultChartOptions = {
    responsive: true,
    maintainAspectRatio: false,
    interaction: { intersect: false, mode: 'index' },
    plugins: {
        legend: { display: false },
        tooltip: {
            backgroundColor: 'rgba(17, 18, 39, 0.95)',
            borderColor: 'rgba(168, 85, 247, 0.2)',
            borderWidth: 1,
            titleFont: { family: 'Inter', weight: '600', size: 12 },
            bodyFont: { family: 'Inter', size: 12 },
            padding: 12,
            cornerRadius: 8,
            displayColors: false,
        },
    },
    scales: {
        x: {
            grid: { color: chartColors.grid, drawBorder: false },
            ticks: { color: chartColors.text, font: { family: 'Inter', size: 11 }, maxTicksLimit: 8 },
        },
        y: {
            grid: { color: chartColors.grid, drawBorder: false },
            ticks: { color: chartColors.text, font: { family: 'Inter', size: 11 } },
        },
    },
};

// Custom inline plugin: draws vertical event lines directly on canvas
function buildEventLinesPlugin(products, labels) {
    // Map each in-range product to the nearest trading-day label index
    const eventsInRange = [];
    if (products && products.length > 0 && labels.length > 0) {
        products.forEach(evt => {
            if (evt.date >= labels[0] && evt.date <= labels[labels.length - 1]) {
                let targetDate = labels.includes(evt.date)
                    ? evt.date
                    : labels.find(d => d >= evt.date) || labels[labels.length - 1];
                eventsInRange.push({ ...evt, targetDate });
            }
        });
    }

    return {
        id: 'eventLines',
        afterDraw(chart) {
            if (eventsInRange.length === 0) return;
            const { ctx: c, chartArea, scales } = chart;
            const xScale = scales.x;
            if (!xScale || !chartArea) return;

            c.save();
            eventsInRange.forEach(evt => {
                const xIndex = labels.indexOf(evt.targetDate);
                if (xIndex < 0) return;
                const x = xScale.getPixelForValue(xIndex);

                // Vertical dashed line
                const lineColor = evt.category === 'collaboration'
                    ? 'rgba(236, 72, 153, 0.8)'
                    : 'rgba(34, 211, 238, 0.8)';
                c.beginPath();
                c.setLineDash([4, 4]);
                c.strokeStyle = lineColor;
                c.lineWidth = 1;
                c.moveTo(x, chartArea.top);
                c.lineTo(x, chartArea.bottom);
                c.stroke();

                // Label tag at top
                const label = evt.title.substring(0, 8) + '…';
                c.setLineDash([]);
                c.font = '9px Inter, sans-serif';
                const textW = c.measureText(label).width;
                const padX = 4, padY = 3;
                const boxW = textW + padX * 2;
                const boxH = 14;
                const boxX = x - boxW / 2;
                const boxY = chartArea.top + 2;

                c.fillStyle = 'rgba(17, 18, 39, 0.92)';
                c.beginPath();
                c.roundRect(boxX, boxY, boxW, boxH, 3);
                c.fill();

                c.strokeStyle = lineColor;
                c.lineWidth = 0.8;
                c.beginPath();
                c.roundRect(boxX, boxY, boxW, boxH, 3);
                c.stroke();

                c.fillStyle = '#f1f5f9';
                c.textAlign = 'center';
                c.textBaseline = 'middle';
                c.fillText(label, x, boxY + boxH / 2);
            });
            c.restore();
        }
    };
}

function renderMainChart(data, canvasId = 'main-chart') {
    if (state.charts[canvasId]) state.charts[canvasId].destroy();
    const ctx = document.getElementById(canvasId);
    if (!ctx) return;

    const labels = data.map(d => d.date);
    const closes = data.map(d => d.close);

    state.charts[canvasId] = new Chart(ctx, {
        type: 'line',
        plugins: [buildEventLinesPlugin(state.products, labels)],
        data: {
            labels,
            datasets: [{
                data: closes,
                borderColor: chartColors.purple,
                backgroundColor: function(context) {
                    const chart = context.chart;
                    const { ctx: c, chartArea } = chart;
                    if (!chartArea) return chartColors.purpleFill;
                    const gradient = c.createLinearGradient(0, chartArea.top, 0, chartArea.bottom);
                    gradient.addColorStop(0, 'rgba(168, 85, 247, 0.15)');
                    gradient.addColorStop(1, 'rgba(168, 85, 247, 0)');
                    return gradient;
                },
                borderWidth: 2,
                fill: true,
                tension: 0.3,
                pointRadius: 0,
                pointHoverRadius: 5,
                pointHoverBackgroundColor: chartColors.purple,
                pointHoverBorderColor: '#fff',
                pointHoverBorderWidth: 2,
            }],
        },
        options: {
            ...defaultChartOptions,
            plugins: {
                ...defaultChartOptions.plugins,
                tooltip: {
                    ...defaultChartOptions.plugins.tooltip,
                    callbacks: {
                        title: (items) => items[0].label,
                        label: (item) => '收盘价: HK$' + parseFloat(item.raw).toFixed(2),
                    },
                },
            },
        },
    });
}

function renderVolumeChart(data) {
    if (state.charts['volume-chart']) state.charts['volume-chart'].destroy();
    const ctx = document.getElementById('volume-chart');
    if (!ctx) return;

    state.charts['volume-chart'] = new Chart(ctx, {
        type: 'bar',
        data: {
            labels: data.map(d => d.date),
            datasets: [{
                data: data.map(d => d.volume),
                backgroundColor: data.map(d =>
                    d.close >= d.open ? 'rgba(52, 211, 153, 0.4)' : 'rgba(239, 68, 68, 0.4)'
                ),
                borderColor: data.map(d =>
                    d.close >= d.open ? chartColors.green : 'rgba(239, 68, 68, 0.8)'
                ),
                borderWidth: 1,
                borderRadius: 2,
            }],
        },
        options: {
            ...defaultChartOptions,
            plugins: {
                ...defaultChartOptions.plugins,
                tooltip: {
                    ...defaultChartOptions.plugins.tooltip,
                    callbacks: {
                        label: (item) => '成交量: ' + (item.raw / 10000).toFixed(0) + '万',
                    },
                },
            },
        },
    });
}

// ── Render: Upcoming Events ──────────────────────
function renderUpcomingEvents(events) {
    const container = document.getElementById('upcoming-events');
    if (!events || events.length === 0) {
        container.innerHTML = '<div class="empty-state"><div class="empty-icon">📭</div><p>暂无产品事件</p></div>';
        return;
    }

    const categoryLabels = {
        blind_box: '盲盒',
        collaboration: '联名',
        store: '门店',
        exhibition: '展会',
        other: '其他',
    };

    // Build the sorted list of known trading days from loaded stock data
    const tradingDays = state.stockData.map(d => d.date).sort();

    // Map each event to its display date and sort descending (newest first)
    const processedEvents = events.map(evt => {
        const displayDate = getNextTradingDate(evt.date, tradingDays);
        return { ...evt, displayDate };
    }).sort((a, b) => b.displayDate.localeCompare(a.displayDate));

    container.innerHTML = processedEvents.map(evt => {
        const isNonTrading = evt.displayDate !== evt.date;
        const adjustBadge = isNonTrading
            ? `<span class="next-trading-badge" title="原定于 ${evt.date}，因非交易日顺延">🕒 顺延 (原 ${evt.date})</span>`
            : '';
        return `
        <div class="event-item">
            <div class="event-date">${evt.displayDate}</div>
            <div class="event-content">
                <div class="event-title">
                    ${evt.title}
                    <span class="event-badge badge-${evt.category}">${categoryLabels[evt.category] || evt.category}</span>
                    ${adjustBadge}
                    ${renderStars(evt.importance || 3)}
                </div>
                <div class="event-desc">${evt.description || ''}</div>
            </div>
        </div>
        `;
    }).join('');
}

function renderStars(n) {
    const max = 5;
    let html = '<span class="importance">';
    for (let i = 0; i < max; i++) {
        html += `<span class="star ${i < n ? '' : 'empty'}">★</span>`;
    }
    return html + '</span>';
}

// ── Render: Cycle Timeline ───────────────────────
function renderCycleTimeline(cycles) {
    const container = document.getElementById('cycle-timeline');
    if (!cycles || cycles.length === 0) {
        container.innerHTML = '<div class="empty-state"><div class="empty-icon">📋</div><p>暂无周期事件</p></div>';
        return;
    }

    const impactColors = ['', chartColors.text, chartColors.cyan, chartColors.amber, chartColors.pink, chartColors.purple];

    container.innerHTML = cycles.map(c => `
        <div class="cycle-item">
            <div class="cycle-indicator ${c.category}"></div>
            <div class="cycle-name">${c.name}</div>
            <div class="cycle-dates">${c.start_date} → ${c.end_date || c.start_date}</div>
            <div class="cycle-impact" style="color: ${impactColors[c.impact_level] || chartColors.text}">
                ${'⚡'.repeat(Math.min(c.impact_level, 5))}
            </div>
        </div>
    `).join('');
}

// ── Page: Stock ──────────────────────────────────
async function loadStockPage() {
    if (state.stockData.length === 0) {
        const res = await api('/stock/daily?limit=365');
        if (res && res.data) state.stockData = res.data;
    }
    renderMainChart(state.stockData, 'stock-chart');
    renderVolumeChart(state.stockData);
}

// ── Page: Products ───────────────────────────────
async function loadProducts(category = '') {
    // Ensure trading-day data is available for the next-trading-day badge
    if (state.stockData.length === 0) {
        const stockRes = await api('/stock/daily?limit=3000');
        if (stockRes && stockRes.data) state.stockData = stockRes.data;
    }

    const url = category ? `/products?category=${category}` : '/products';
    const res = await api(url);
    if (res && res.data) {
        state.products = res.data;
        renderProductsList(state.products);
    }
}

function renderProductsList(products) {
    const container = document.getElementById('products-list');
    if (!products || products.length === 0) {
        container.innerHTML = '<div class="empty-state"><div class="empty-icon">🎁</div><p>暂无产品事件</p></div>';
        return;
    }

    const categoryLabels = {
        blind_box: '🎲 盲盒',
        collaboration: '🤝 联名',
        store: '🏪 门店',
        exhibition: '🎪 展会',
        other: '📌 其他',
    };

    // Build the sorted list of known trading days from loaded stock data
    const tradingDays = state.stockData.map(d => d.date).sort();

    // Map each product to its display date and sort descending (newest first)
    const processedProducts = products.map(evt => {
        const displayDate = getNextTradingDate(evt.date, tradingDays);
        return { ...evt, displayDate };
    }).sort((a, b) => b.displayDate.localeCompare(a.displayDate));

    container.innerHTML = processedProducts.map(evt => {
        const isNonTrading = evt.displayDate !== evt.date;
        const adjustBadge = isNonTrading
            ? `<span class="next-trading-badge" title="原定于 ${evt.date}，因非交易日顺延">🕒 顺延 (原 ${evt.date})</span>`
            : '';
        return `
        <div class="event-item">
            <div class="event-date">${evt.displayDate}</div>
            <div class="event-content">
                <div class="event-title">
                    ${evt.title}
                    <span class="event-badge badge-${evt.category}">${categoryLabels[evt.category] || evt.category}</span>
                    ${adjustBadge}
                    ${renderStars(evt.importance || 3)}
                </div>
                <div class="event-desc">
                    ${evt.ip_name ? '<strong>IP:</strong> ' + evt.ip_name + ' · ' : ''}
                    ${evt.description || ''}
                </div>
            </div>
        </div>
        `;
    }).join('');
}

// ── Page: Finance ────────────────────────────────
async function loadFinance() {
    const res = await api('/finance/reports');
    if (res && res.data) {
        state.financeReports = res.data;
        renderFinanceTable(state.financeReports);
        renderFinanceChart(state.financeReports);
    } else {
        document.getElementById('finance-table').innerHTML =
            '<div class="empty-state"><div class="empty-icon">💰</div><p>暂无财务数据，请点击"拉取财务数据"按钮</p></div>';
    }
}

function renderFinanceTable(reports) {
    const container = document.getElementById('finance-table');
    if (!reports || reports.length === 0) {
        container.innerHTML = '<div class="empty-state"><div class="empty-icon">💰</div><p>暂无财务数据，请点击"拉取财务数据"</p></div>';
        return;
    }

    const formatNum = (v) => {
        if (v == null) return '--';
        if (Math.abs(v) >= 1e8) return (v / 1e8).toFixed(2) + '亿';
        if (Math.abs(v) >= 1e4) return (v / 1e4).toFixed(0) + '万';
        return v.toFixed(2);
    };

    const formatPct = (v) => {
        if (v == null) return '--';
        const cls = v >= 0 ? 'positive' : 'negative';
        return `<span class="${cls}">${v >= 0 ? '+' : ''}${v.toFixed(1)}%</span>`;
    };

    container.innerHTML = `
        <table class="finance-table">
            <thead>
                <tr>
                    <th>报告期</th>
                    <th>营收</th>
                    <th>营收同比</th>
                    <th>净利润</th>
                    <th>净利润同比</th>
                    <th>毛利率</th>
                    <th>净利率</th>
                    <th>ROE</th>
                </tr>
            </thead>
            <tbody>
                ${reports.map(r => `
                    <tr>
                        <td>${r.report_date || '--'}</td>
                        <td>${formatNum(r.revenue)}</td>
                        <td>${formatPct(r.revenue_yoy)}</td>
                        <td>${formatNum(r.net_profit)}</td>
                        <td>${formatPct(r.net_profit_yoy)}</td>
                        <td>${r.gross_margin != null ? r.gross_margin.toFixed(1) + '%' : '--'}</td>
                        <td>${r.net_margin != null ? r.net_margin.toFixed(1) + '%' : '--'}</td>
                        <td>${r.roe != null ? r.roe.toFixed(1) + '%' : '--'}</td>
                    </tr>
                `).join('')}
            </tbody>
        </table>
    `;
}

function renderFinanceChart(reports) {
    if (state.charts['finance-chart']) state.charts['finance-chart'].destroy();
    const ctx = document.getElementById('finance-chart');
    if (!ctx || !reports || reports.length === 0) return;

    const sorted = [...reports].reverse();

    state.charts['finance-chart'] = new Chart(ctx, {
        type: 'bar',
        data: {
            labels: sorted.map(r => r.report_date),
            datasets: [
                {
                    label: '营收',
                    data: sorted.map(r => r.revenue ? r.revenue / 1e8 : null),
                    backgroundColor: 'rgba(168, 85, 247, 0.5)',
                    borderColor: chartColors.purple,
                    borderWidth: 1,
                    borderRadius: 4,
                },
                {
                    label: '净利润',
                    data: sorted.map(r => r.net_profit ? r.net_profit / 1e8 : null),
                    backgroundColor: 'rgba(34, 211, 238, 0.5)',
                    borderColor: chartColors.cyan,
                    borderWidth: 1,
                    borderRadius: 4,
                },
            ],
        },
        options: {
            ...defaultChartOptions,
            plugins: {
                ...defaultChartOptions.plugins,
                legend: { display: true, position: 'top', labels: { color: chartColors.text, font: { family: 'Inter', size: 11 } } },
                tooltip: {
                    ...defaultChartOptions.plugins.tooltip,
                    callbacks: { label: (item) => item.dataset.label + ': ' + (item.raw ? item.raw.toFixed(2) + '亿' : '--') },
                },
            },
            scales: {
                ...defaultChartOptions.scales,
                x: {
                    ...defaultChartOptions.scales.x,
                    ticks: {
                        ...defaultChartOptions.scales.x.ticks,
                        autoSkip: true,
                        maxRotation: 0,
                        minRotation: 0,
                    }
                },
                y: { ...defaultChartOptions.scales.y, ticks: { ...defaultChartOptions.scales.y.ticks, callback: v => v + '亿' } },
            },
        },
    });
}

// ── Page: Cycles ─────────────────────────────────
async function loadCycles(category = '') {
    const url = category ? `/cycles?category=${category}` : '/cycles';
    const res = await api(url);
    if (res && res.data) {
        state.cycles = res.data;
        renderFullCyclesList(state.cycles);
    }
}

function renderFullCyclesList(cycles) {
    const container = document.getElementById('cycles-list');
    if (!cycles || cycles.length === 0) {
        container.innerHTML = '<div class="empty-state"><div class="empty-icon">🔄</div><p>暂无周期事件</p></div>';
        return;
    }

    const categoryLabels = {
        ecommerce: '🛒 电商大促',
        earnings: '📊 季报/年报',
        seasonal: '🌤 月份效应',
        macro: '🏦 宏观周期',
    };

    container.innerHTML = cycles.map(c => `
        <div class="cycle-item">
            <div class="cycle-indicator ${c.category}"></div>
            <div class="cycle-name">
                <strong>${c.name}</strong>
                <span class="event-badge badge-${c.category === 'ecommerce' ? 'collaboration' : c.category === 'earnings' ? 'blind_box' : 'store'}">
                    ${categoryLabels[c.category] || c.category}
                </span>
            </div>
            <div class="cycle-dates">${c.start_date} → ${c.end_date || c.start_date}</div>
            <div class="cycle-impact">${renderStars(c.impact_level)}</div>
        </div>
        <div class="event-desc" style="padding: 0 0 12px 20px; font-size: 12px; color: var(--text-muted);">
            ${c.description || ''} · <em>${c.recurrence}</em>
        </div>
    `).join('');
}

// ── Page: Sentiment ──────────────────────────────
async function loadSentiment() {
    console.log('📡 [Sentiment] Loading data from API...');
    const res = await api('/sentiment?limit=5000');
    if (res && res.data) {
        console.log(`✅ [Sentiment] Received ${res.data.length} records.`);
        if (res.data.length > 0) {
            console.table(res.data.slice(0, 5)); // Print first 5 for review
        }
        state.sentimentData = res.data;
        renderSentimentChart(state.sentimentData);
    } else {
        console.warn('⚠️ [Sentiment] No data found, triggering refresh...');
        // Trigger mock data generation
        const refreshRes = await api('/sentiment/refresh', { method: 'POST' });
        console.log('🔄 [Sentiment] Refresh result:', refreshRes);
        const retry = await api('/sentiment?limit=5000');
        if (retry && retry.data) {
            console.log(`✅ [Sentiment] Received ${retry.data.length} records after refresh.`);
            state.sentimentData = retry.data;
            renderSentimentChart(state.sentimentData);
        }
    }
}

function renderSentimentChart(data) {
    if (state.charts['sentiment-chart']) state.charts['sentiment-chart'].destroy();
    const ctx = document.getElementById('sentiment-chart');
    if (!ctx || !data || data.length === 0) return;

    // Group by keyword + source
    const series = {};
    const sourceCounts = {};
    
    data.forEach(d => {
        let label = d.keyword;
        let sourceKey = 'general';
        
        if (d.source && d.source.includes('twitter')) {
            label += ' (X/Twitter)';
            sourceKey = 'twitter';
        } else if (d.source && d.source.includes('tiktok')) {
            label += ' (TikTok)';
            sourceKey = 'tiktok';
        } else if (d.source && d.source.includes('instagram')) {
            label += ' (Instagram)';
            sourceKey = 'instagram';
        } else if (d.source && d.source.includes('facebook')) {
            label += ' (Facebook)';
            sourceKey = 'facebook';
        } else if (d.source && d.source.includes('xiaohongshu')) {
            label += ' (小红书/RedNote)';
            sourceKey = 'xiaohongshu';
        } else {
            label += ' (Google Trends)';
            sourceKey = 'google';
        }
        
        sourceCounts[sourceKey] = (sourceCounts[sourceKey] || 0) + 1;
        
        if (!series[label]) series[label] = { data: [], sourceKey: sourceKey };
        series[label].data.push(d);
    });

    console.log('📊 [Sentiment Chart] Data distribution by source:', sourceCounts);

    const datasets = Object.entries(series).map(([label, info], i) => {
        const sorted = [...info.data].sort((a, b) => a.date.localeCompare(b.date));
        
        // Define styles per source
        let borderColor = chartColors.cyan;
        let borderDash = [];
        let borderWidth = 1.5;

        switch(info.sourceKey) {
            case 'twitter':
                borderColor = chartColors.cyan;
                borderDash = [5, 5];
                borderWidth = 2;
                break;
            case 'tiktok':
                borderColor = chartColors.gray;
                borderDash = [2, 2];
                borderWidth = 2;
                break;
            case 'instagram':
                borderColor = chartColors.pink;
                borderDash = [];
                borderWidth = 2;
                break;
            case 'facebook':
                borderColor = chartColors.blue;
                borderDash = [10, 5];
                borderWidth = 1.5;
                break;
            case 'xiaohongshu':
                borderColor = chartColors.red;
                borderDash = [8, 4];
                borderWidth = 2;
                break;
            default: // google trends
                borderColor = chartColors.purple;
                borderDash = [];
                borderWidth = 1.5;
                break;
        }

        return {
            label: label,
            data: sorted.map(d => ({ x: d.date, y: d.index_value })),
            borderColor: borderColor,
            backgroundColor: borderColor.replace('1)', '0.05)'),
            borderWidth: borderWidth,
            borderDash: borderDash,
            fill: false,
            tension: 0.3,
            pointRadius: 0,
            pointHoverRadius: 4,
        };
    });

    // Collect all dates for labels
    const allDates = [...new Set(data.map(d => d.date))].sort();

    state.charts['sentiment-chart'] = new Chart(ctx, {
        type: 'line',
        data: { labels: allDates, datasets },
        options: {
            ...defaultChartOptions,
            plugins: {
                ...defaultChartOptions.plugins,
                legend: {
                    display: true,
                    position: 'top',
                    labels: { color: chartColors.text, font: { family: 'Inter', size: 11 }, usePointStyle: true },
                },
            },
        },
    });
}

// ── Chart Range Controls ─────────────────────────
function initChartControls() {
    document.querySelectorAll('.chart-controls').forEach(controlGroup => {
        controlGroup.querySelectorAll('.chip').forEach(chip => {
            chip.addEventListener('click', async () => {
                const range = parseInt(chip.dataset.range);

                // Update active chip
                controlGroup.querySelectorAll('.chip').forEach(c => c.classList.remove('active'));
                chip.classList.add('active');

                // Reload data with new range
                const res = await api(`/stock/daily?limit=${range}`);
                if (res && res.data) {
                    state.stockData = res.data;

                    // Determine which chart to update
                    const card = controlGroup.closest('.chart-card');
                    const canvas = card.querySelector('canvas');
                    if (canvas) {
                        renderMainChart(state.stockData, canvas.id);
                    }
                }
            });
        });
    });
}

// ── Refresh Button ───────────────────────────────
function initRefreshButton() {
    const btn = document.getElementById('btn-refresh');
    btn.addEventListener('click', async () => {
        btn.disabled = true;
        btn.innerHTML = '<span class="btn-icon">⏳</span> 刷新中...';
        showToast('正在拉取最新数据...', 'info');

        const res = await api('/stock/refresh', { method: 'POST' });
        if (res && res.success) {
            showToast(`✅ 数据刷新成功！新增 ${res.data?.new_rows || 0} 条记录`, 'success');
            await loadDashboard();
        } else {
            showToast('❌ 数据刷新失败，请稍后重试', 'error');
        }

        btn.disabled = false;
        btn.innerHTML = '<span class="btn-icon">🔄</span> 刷新';
    });

    // Finance refresh
    const finBtn = document.getElementById('btn-refresh-finance');
    if (finBtn) {
        finBtn.addEventListener('click', async () => {
            finBtn.disabled = true;
            finBtn.innerHTML = '<span class="btn-icon">⏳</span> 拉取中...';
            showToast('正在拉取财务数据...', 'info');

            const res = await api('/finance/refresh', { method: 'POST' });
            if (res) {
                showToast('✅ 财务数据刷新完成', 'success');
                await loadFinance();
            } else {
                showToast('❌ 财务数据拉取失败', 'error');
            }

            finBtn.disabled = false;
            finBtn.innerHTML = '<span class="btn-icon">🔄</span> 拉取财务数据';
        });
    }

    // Sentiment refresh
    const sentBtn = document.getElementById('btn-refresh-sentiment');
    if (sentBtn) {
        sentBtn.addEventListener('click', async () => {
            sentBtn.disabled = true;
            showToast('正在刷新热度数据...', 'info');

            await api('/sentiment/refresh', { method: 'POST' });
            showToast('✅ 热度数据刷新完成', 'success');
            await loadSentiment();

            sentBtn.disabled = false;
        });
    }
}

// ── Filter Controls ──────────────────────────────
function initFilters() {
    const productFilter = document.getElementById('product-filter');
    if (productFilter) {
        productFilter.addEventListener('change', () => {
            loadProducts(productFilter.value);
        });
    }

    const cycleFilter = document.getElementById('cycle-filter');
    if (cycleFilter) {
        cycleFilter.addEventListener('change', () => {
            loadCycles(cycleFilter.value);
        });
    }
}

// ── Toast Notification ───────────────────────────
function showToast(message, type = 'info') {
    const existing = document.querySelector('.toast');
    if (existing) existing.remove();

    const toast = document.createElement('div');
    toast.className = `toast ${type}`;
    toast.textContent = message;
    document.body.appendChild(toast);

    setTimeout(() => toast.remove(), 3000);
}

// ── Init ─────────────────────────────────────────
document.addEventListener('DOMContentLoaded', () => {
    initNavigation();
    initChartControls();
    initRefreshButton();
    initFilters();

    // Load initial page
    loadDashboard();
});
