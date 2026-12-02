// BACKEND_URL - uses config.js if available, otherwise fallback to localhost
const BACKEND_URL = window.BACKEND_URL || 'http://localhost:5000';
let currentEditId = null;
let editMode = false;
let categories = [];
let stores = [];
let offers = [];
let events = [];
let currentEventEditId = null;
let userPage = 1;
let userPages = 1;
let userAccountsById = new Map();
let activeUserActionId = null;

// Chart instances
let charts = {
    mallPulse: null,
    visitorTrend: null,
    categoryDist: null,
    segmentation: null,
    chatbotTrend: null
};

// Error and Loading Handlers
function showLoading(elementId, message = 'Loading data...') {
    const el = document.getElementById(elementId);
    if (el) el.innerHTML = `<div class="state-container"><div class="skeleton"></div><div class="skeleton" style="width:70%"></div><div style="font-size:12px">${message}</div></div>`;
}

function renderChatAnalyticsList(elementId, entries, nameKey) {
    const container = document.getElementById(elementId);
    if (!container) return;
    container.textContent = '';
    if (!entries || entries.length === 0) {
        showEmpty(elementId, 'No repeated activity in this period.');
        return;
    }
    entries.forEach(entry => {
        const row = document.createElement('div');
        row.style.cssText = 'display:flex;justify-content:space-between;gap:16px;padding:10px 0;border-bottom:1px solid var(--border-light);font-size:14px;';
        const name = document.createElement('span');
        name.textContent = entry[nameKey];
        const count = document.createElement('strong');
        count.textContent = Number(entry.count).toLocaleString();
        row.append(name, count);
        container.appendChild(row);
    });
}

async function loadChatbotAnalytics() {
    const periodSelect = document.getElementById('chatAnalyticsPeriod');
    const period = periodSelect ? periodSelect.value : '30d';
    try {
        const response = await fetch(
            `${BACKEND_URL}/api/admin/analytics/conversations?period=${encodeURIComponent(period)}`,
            { headers: API_HEADERS() }
        );
        if (!response.ok) throw new Error('Unable to load chatbot analytics');
        const data = await response.json();
        const summary = data.summary || {};
        const forecast = data.forecast || {};

        document.getElementById('chatAnalyticsConversations').textContent =
            Number(summary.conversations || 0).toLocaleString();
        document.getElementById('chatAnalyticsQueries').textContent =
            Number(summary.user_queries || 0).toLocaleString();
        document.getElementById('chatAnalyticsFallbackRate').textContent =
            `${Number(summary.fallback_rate_percent || 0).toLocaleString()}%`;
        document.getElementById('chatAnalyticsForecast').textContent =
            forecast.available
                ? Number(forecast.expected_queries_next_7_days).toLocaleString()
                : 'Unavailable';
        document.getElementById('chatAnalyticsForecastMethod').textContent =
            forecast.available
                ? `${forecast.method}; ${forecast.data_points} questions across ${forecast.active_days} active days`
                : (forecast.message || 'Not enough conversation history');

        if (charts.chatbotTrend) {
            charts.chatbotTrend.data.labels = (data.daily_queries || []).map(day => day.date);
            charts.chatbotTrend.data.datasets[0].data =
                (data.daily_queries || []).map(day => day.count);
            charts.chatbotTrend.update();
        }
        renderChatAnalyticsList('chatIntentList', data.intent_distribution, 'intent');
        renderChatAnalyticsList('chatTermsList', data.top_terms, 'term');

        const coverage = data.coverage || {};
        document.getElementById('chatAnalyticsCoverage').textContent =
            `Source: ${coverage.source || 'chat messages'} · ` +
            `${coverage.analyzed_user_messages || 0} of ${coverage.total_user_messages || 0} questions analyzed` +
            (coverage.analysis_truncated ? ' (analysis capped at 5,000 most recent questions)' : '');
    } catch (error) {
        console.error('Error loading chatbot analytics:', error);
        showError('chatIntentList', 'Failed to load chatbot analytics', 'loadChatbotAnalytics');
        showEmpty('chatTermsList', 'Analytics unavailable.');
    }
}

function showError(elementId, message = 'Failed to load data', retryFn = null) {
    const el = document.getElementById(elementId);
    if (!el) return;
    const retryBtn = retryFn ? `<button class="btn-secondary" style="margin-top: 12px" onclick="${retryFn}()">Retry</button>` : '';
    el.innerHTML = `<div class="state-container" style="color: var(--danger)"><i data-lucide="alert-circle" size="24"></i><p>${message}</p>${retryBtn}</div>`;
    if(window.lucide) window.lucide.createIcons();
}

function showEmpty(elementId, message = 'No data available yet') {
    const el = document.getElementById(elementId);
    if (!el) return;
    el.innerHTML = `<div class="state-container"><i data-lucide="inbox" size="24"></i><p>${message}</p></div>`;
    if(window.lucide) window.lucide.createIcons();
}

// Initialize charts
function initCharts() {
    Chart.defaults.font.family = "'Inter', sans-serif";
    Chart.defaults.color = "#6B6B6B";
    
    // Mall Pulse
    const pulseCtx = document.getElementById('mallPulseChart');
    if (pulseCtx) {
        charts.mallPulse = new Chart(pulseCtx, {
            type: 'line',
            data: {
                labels: [],
                datasets: [{
                    label: 'Live Activity',
                    data: [],
                    borderColor: '#C9A45C',
                    backgroundColor: 'rgba(201, 164, 92, 0.1)',
                    tension: 0.4,
                    fill: true
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: { legend: { display: false } },
                scales: { 
                    y: { beginAtZero: true, grid: { color: 'rgba(0,0,0,0.04)' } },
                    x: { grid: { display: false } }
                }
            }
        });
    }

    // Visitor Trend
    const visitorCtx = document.getElementById('visitorTrendChart');
    if (visitorCtx) {
        charts.visitorTrend = new Chart(visitorCtx, {
            type: 'bar',
            data: {
                labels: [],
                datasets: [{
                    label: 'Visitors',
                    data: [],
                    backgroundColor: '#1C1C1C',
                    borderRadius: 4
                }]
            },
            options: {
                responsive: true, maintainAspectRatio: false,
                plugins: { legend: { display: false } }
            }
        });
    }

    // Category Distribution
    const catCtx = document.getElementById('categoryDistChart');
    if (catCtx) {
        charts.categoryDist = new Chart(catCtx, {
            type: 'doughnut',
            data: {
                labels: [],
                datasets: [{
                    data: [],
                    backgroundColor: ['#1C1C1C', '#C9A45C', '#10B981', '#F59E0B', '#3B82F6', '#8B5CF6']
                }]
            },
            options: { responsive: true, maintainAspectRatio: false }
        });
    }

    // Segmentation
    const segCtx = document.getElementById('segmentationChart');
    if (segCtx) {
        charts.segmentation = new Chart(segCtx, {
            type: 'pie',
            data: {
                labels: [],
                datasets: [{
                    data: [],
                    backgroundColor: ['#8B5CF6', '#10B981', '#3B82F6', '#F59E0B']
                }]
            },
            options: { responsive: true, maintainAspectRatio: false }
        });
    }

    const chatbotCtx = document.getElementById('chatbotTrendChart');
    if (chatbotCtx && !charts.chatbotTrend) {
        charts.chatbotTrend = new Chart(chatbotCtx, {
            type: 'line',
            data: {
                labels: [],
                datasets: [{
                    label: 'Customer questions',
                    data: [],
                    borderColor: '#3B82F6',
                    backgroundColor: 'rgba(59, 130, 246, 0.1)',
                    tension: 0.25,
                    fill: true
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: { legend: { display: false } },
                scales: {
                    y: { beginAtZero: true, ticks: { precision: 0 } },
                    x: { grid: { display: false } }
                }
            }
        });
    }
}

// Check admin role
function checkAuth() {
    const userType = localStorage.getItem('userType');
    const user = JSON.parse(localStorage.getItem('user') || '{}');
    if (userType !== 'admin') {
        window.location.replace('index.html');
        return;
    }
    if (document.getElementById('adminName')) {
        document.getElementById('adminName').textContent = user.name || 'Admin';
    }
    initCharts();
    loadOverviewData();
}

const API_HEADERS = () => ({
    'Authorization': `Bearer ${localStorage.getItem('token')}`
});

async function loadLiveStats() {
    try {
        const response = await fetch(`${BACKEND_URL}/api/admin/stats/live`, {
            headers: API_HEADERS(),
        });
        if (!response.ok) throw new Error('Unable to load live dashboard stats');
        const data = await response.json();
        document.getElementById('kpiActiveVisitors').textContent =
            Number(data.active_sessions || 0).toLocaleString();
        document.getElementById('kpiAiQueries').textContent =
            Number(data.today_messages || 0).toLocaleString();
    } catch (error) {
        console.error('Error loading live dashboard stats:', error);
    }
}

// Load Overview (KPIs + Pulse)
async function loadOverviewData() {
    try {
        const liveRes = await fetch(`${BACKEND_URL}/api/admin/stats/live`, { headers: API_HEADERS() });
        const live = liveRes.ok ? await liveRes.json() : {};

        document.getElementById('kpiActiveVisitors').textContent = Number(live.active_sessions ?? 0).toLocaleString();
        document.getElementById('kpiAiQueries').textContent = Number(live.today_messages ?? 0).toLocaleString();

        const overviewRes = await fetch(`${BACKEND_URL}/api/admin/analytics/overview`, { headers: API_HEADERS() });
        if (!overviewRes.ok) throw new Error('API failed');
        const overview = await overviewRes.json();

        document.getElementById('kpiTotalVisitors').textContent = Number(overview.total_visitors ?? overview.unique_visitors ?? 0).toLocaleString();
        document.getElementById('kpiNavRequests').textContent = Number(overview.navigation_requests ?? 0).toLocaleString();
        document.getElementById('kpiStoreEngagement').textContent = Number(overview.store_engagements ?? ((overview.store_views || 0) + (overview.store_searches || 0))).toLocaleString();
        document.getElementById('kpiOfferInteractions').textContent = Number(overview.offer_interactions ?? ((overview.offer_views || 0) + (overview.offer_clicks || 0))).toLocaleString();
        document.getElementById('kpiUpcomingEvents').textContent = Number(overview.upcoming_events ?? 0).toLocaleString();
        document.getElementById('kpiFeedback').textContent = Number(overview.pending_feedback ?? 0).toLocaleString();

        // Update pulse chart
        if (charts.mallPulse && Array.isArray(overview.visitor_trend)) {
            charts.mallPulse.data.labels = overview.visitor_trend.map(d => d.date);
            charts.mallPulse.data.datasets[0].data = overview.visitor_trend.map(d => d.count);
            charts.mallPulse.update();
        }
    } catch (e) {
        console.error('Error loading overview:', e);
    }
}

// Load MallBuddy Insights
async function loadInsightsData() {
    showLoading('insightsContainer');
    try {
        const res = await fetch(`${BACKEND_URL}/api/admin/analytics/insights`, { headers: API_HEADERS() });
        if (!res.ok) throw new Error('Network error');
        const data = await res.json();
        const container = document.getElementById('insightsContainer');

        if (!data.insights || data.insights.length === 0) {
            showEmpty('insightsContainer', 'No business insights generated yet.');
            return;
        }

        container.innerHTML = data.insights.map(i => `
            <div class="insight-card insight-${escapeHtml(i.severity || 'low')}">
                <span class="insight-type-badge">${escapeHtml(i.insight_type)}</span>
                <div class="insight-title">✦ ${escapeHtml(i.title)}</div>
                <p style="color: var(--text-secondary); margin-bottom: 12px; font-size: 14px;">${escapeHtml(i.summary)}</p>
                <div class="insight-evidence">
                    <strong>Evidence:</strong> ${escapeHtml(typeof i.evidence === 'object' ? JSON.stringify(i.evidence) : (i.evidence || 'N/A'))}
                </div>
                <div class="insight-action">
                    <i data-lucide="zap" size="18" style="color: var(--warning); margin-top: 2px;"></i>
                    <div>
                        <strong style="display: block; margin-bottom: 4px;">Recommended Action:</strong>
                        ${escapeHtml(i.recommendation || 'No action recommended.')}
                    </div>
                </div>
            </div>
        `).join('');
        if (window.lucide) window.lucide.createIcons();
    } catch (e) {
        console.error(e);
        showError('insightsContainer', 'Failed to load business insights', 'loadInsightsData');
    }
}

// Load Store Performance (Custom visual bars + Category Chart)
async function loadStoresPerfData() {
    showLoading('topStoresContainer');
    try {
        const overviewRes = await fetch(`${BACKEND_URL}/api/admin/analytics/overview`, { headers: API_HEADERS() });
        const overview = await overviewRes.json();
        const container = document.getElementById('topStoresContainer');

        if (!overview.top_stores || overview.top_stores.length === 0) {
            showEmpty('topStoresContainer', 'No store engagement data available.');
        } else {
            const maxViews = Math.max(1, ...overview.top_stores.map(s => Number(s.views || 0)));
            container.innerHTML = overview.top_stores.map((s, idx) => {
                const viewsVal = Number(s.views || 0);
                const widthPercent = (viewsVal / maxViews) * 100;
                return `
                <div class="store-ranking-item">
                    <div class="store-rank">#${idx + 1}</div>
                    <div class="store-name">${escapeHtml(s.store_name)}</div>
                    <div class="store-bar-track">
                        <div class="store-bar-fill" style="width: ${widthPercent}%"></div>
                    </div>
                    <div class="store-value">${viewsVal}</div>
                </div>
                `;
            }).join('');
        }

        const statsRes = await fetch(`${BACKEND_URL}/api/admin/analytics`, { headers: API_HEADERS() });
        const stats = await statsRes.json();
        if (charts.categoryDist && stats.stores_by_category) {
            charts.categoryDist.data.labels = stats.stores_by_category.map(c => c.category);
            charts.categoryDist.data.datasets[0].data = stats.stores_by_category.map(c => c.count);
            charts.categoryDist.update();
        }
    } catch (e) {
        showError('topStoresContainer', 'Failed to load store performance', 'loadStoresPerfData');
    }
}

function loadSegmentsData() {
    fetch(`${BACKEND_URL}/api/admin/analytics/segments`, { headers: API_HEADERS() })
    .then(r => {
        if (!r.ok) throw new Error('Unable to load customer segments');
        return r.json();
    })
    .then(data => {
        if (charts.segmentation && data.segments && data.segments.length > 0) {
            charts.segmentation.data.labels = data.segments.map(s => s.segment_name);
            charts.segmentation.data.datasets[0].data = data.segments.map(s => s.count);
            charts.segmentation.update();
        } else if (data.segments && data.segments.length === 0) {
            showEmpty('segmentsContainer', 'No customer segmentation data recorded yet.');
        }
    })
    .catch(() => {
        showError('segmentsContainer', 'Failed to load customer segments', 'loadSegmentsData');
    });
}

// Hook into switchTab
window.switchTab = window.switchTab || function(tab) {
    // Close sidebar on mobile after clicking
    const sidebar = document.getElementById('sidebar');
    if (sidebar && sidebar.classList.contains('open')) {
        sidebar.classList.remove('open');
    }

    if (tab === 'overview') loadOverviewData();
    else if (tab === 'insights') loadInsightsData();
    else if (tab === 'stores-perf') loadStoresPerfData();
    else if (tab === 'segments') loadSegmentsData();
    else if (tab === 'visitors') {
        fetch(`${BACKEND_URL}/api/admin/analytics/visitors`, { headers: API_HEADERS() })
        .then(r => r.json()).then(data => {
            const trend = data.daily_visitor_trend || data.daily_stats || [];
            if (charts.visitorTrend) {
                charts.visitorTrend.data.labels = trend.map(d => d.date);
                charts.visitorTrend.data.datasets[0].data = trend.map(d => d.sessions ?? d.unique_visitors ?? d.count ?? 0);
                charts.visitorTrend.update();
            }
        });
    }
    else if (tab === 'search-intel') {
        showLoading('searchKeywordsContainer');
        fetch(`${BACKEND_URL}/api/admin/chats/popular-questions`, { headers: API_HEADERS() })
        .then(r => {
            if (!r.ok) throw new Error('Unable to load chatbot terms');
            return r.json();
        }).then(data => {
            const container = document.getElementById('searchKeywordsContainer');
            if (container && data.popular_keywords && data.popular_keywords.length > 0) {
                container.innerHTML = data.popular_keywords.map(k =>
                    `<div style="background: var(--bg-main); padding: 8px 16px; border-radius: 20px; font-size: 13px; font-weight: 500; color: var(--text-primary); border: 1px solid var(--border-light);">${escapeHtml(k.word)} <span style="color: var(--text-secondary); margin-left: 4px;">${Number(k.count)}</span></div>`
                ).join('');
            } else if (container) {
                showEmpty('searchKeywordsContainer', 'No search queries logged yet.');
            }
        }).catch(() => showError('searchKeywordsContainer', 'Failed to load search data'));
    }
    else if (tab === 'chatbot-intel') loadChatbotAnalytics();
    else if (tab === 'nav-intel') {
        fetch(`${BACKEND_URL}/api/admin/analytics/navigation`, { headers: API_HEADERS() })
        .then(r => r.json()).then(data => {
            const tbody = document.getElementById('navDestTbody');
            const rows = data.popular_destinations || data.top_destinations || [];
            if (tbody && rows.length > 0) {
                tbody.innerHTML = rows.map(d =>
                    `<tr><td>${escapeHtml(d.store_name || d.destination)}</td><td style="font-weight:600">${Number(d.navigation_requests ?? d.requests ?? 0)}</td></tr>`
                ).join('');
            } else if (tbody) {
                tbody.innerHTML = '<tr><td colspan="2" class="text-center" style="color:var(--text-secondary)">No destination data available.</td></tr>';
            }
        }).catch(() => {
            const tbody = document.getElementById('navDestTbody');
            if (tbody) tbody.innerHTML = '<tr><td colspan="2" class="text-center" style="color:var(--text-secondary)">Failed to load navigation data</td></tr>';
        });
    }
    else if (tab === 'users') loadUsers();
    else if (tab === 'chats') loadChats();
    else if (tab === 'stores') loadStores();
    else if (tab === 'offers') loadOffers();
    else if (tab === 'events') loadEvents();
    else if (tab === 'facilities') loadFacilities();
    else if (tab === 'feedback') loadFeedback();
    else if (tab === 'logs') loadLogs();
}

async function loadAnalytics() {
    loadOverviewData();
}


// ================= EXISTING CRUD (STORES/OFFERS/EVENTS) =================

// Load categories
async function loadCategories() {
    try {
        console.log('Loading categories from:', `${BACKEND_URL}/api/stores/categories`);
        const response = await fetch(`${BACKEND_URL}/api/stores/categories`);

        if (!response.ok) {
            throw new Error(`HTTP error! status: ${response.status}`);
        }

        const data = await response.json();
        console.log('Categories loaded:', data);
        categories = data.categories || [];

        const select = document.getElementById('storeCategory');
        if (select) {
            select.innerHTML = '<option value="">Select Category</option>';
            if (categories.length === 0) {
                select.innerHTML += '<option value="" disabled>No categories available - please refresh</option>';
                console.warn('No categories found in database');
            } else {
                categories.forEach(cat => {
                    select.innerHTML += `<option value="${cat.id}">${cat.icon || ''} ${cat.name}</option>`;
                });
                console.log(`${categories.length} categories loaded into dropdown`);
            }
        }

        // Load stores after categories are ready (for offers dropdown)
        await loadStores();

    } catch (error) {
        console.error('Error loading categories:', error);
        const select = document.getElementById('storeCategory');
        if (select) {
            select.innerHTML = '<option value="">Error loading categories - please refresh</option>';
        }
        // Show user-friendly alert for critical errors
        if (!navigator.onLine) {
            alert('Network error: Please check your internet connection and refresh the page.');
        }
    }
}

// Load stores
async function loadStores() {
    try {
        const response = await fetch(`${BACKEND_URL}/api/admin/stores`, { headers: API_HEADERS() });
        const data = await response.json();
        stores = data.stores;

        const tbody = document.querySelector('#storesTable tbody');
        tbody.innerHTML = '';

        stores.forEach(store => {
            tbody.innerHTML += `
                <tr>
                    <td>${escapeHtml(store.name)}</td>
                    <td>${escapeHtml(store.category_name || 'N/A')}</td>
                    <td>${escapeHtml(store.floor)}</td>
                    <td>${escapeHtml(store.unit)}</td>
                    <td>${escapeHtml(store.status)}</td>
                    <td>
                        <button class="btn-edit" onclick="editStore(${Number(store.id)})">Edit</button>
                        <button class="btn-delete" onclick="deleteStore(${Number(store.id)})">Delete</button>
                    </td>
                </tr>
            `;
        });

        // Update store select in offer form
        const offerStoreSelect = document.getElementById('offerStore');
        if (offerStoreSelect) {
            offerStoreSelect.innerHTML = '<option value="">Select Store</option>';
            stores.forEach(store => {
                offerStoreSelect.innerHTML += `<option value="${Number(store.id)}">${escapeHtml(store.name)}</option>`;
            });
        }
    } catch (error) {
        console.error('Error loading stores:', error);
    }
}

// Store Modal
function openStoreModal() {
    editMode = false;
    currentEditId = null;
    document.getElementById('storeModalTitle').textContent = 'Add Store';
    document.getElementById('storeForm').reset();
    if (document.getElementById('storeStatus')) document.getElementById('storeStatus').value = 'open';
    document.getElementById('storeModal').style.display = 'flex';
}

function closeStoreModal() {
    document.getElementById('storeModal').style.display = 'none';
}

function editStore(id) {
    const store = stores.find(s => s.id === id);
    if (!store) return;

    editMode = true;
    currentEditId = id;
    document.getElementById('storeModalTitle').textContent = 'Edit Store';
    document.getElementById('storeName').value = store.name;
    document.getElementById('storeCategory').value = store.category_id;
    document.getElementById('storeFloor').value = store.floor;
    document.getElementById('storeUnit').value = store.unit;
    document.getElementById('storeDescription').value = store.description || '';
    if (document.getElementById('storeStatus')) document.getElementById('storeStatus').value = store.status || 'open';
    document.getElementById('storeModal').style.display = 'flex';
}

async function deleteStore(id) {
    if (!confirm('Are you sure you want to delete this store?')) return;

    try {
        const response = await fetch(`${BACKEND_URL}/api/admin/stores/${id}`, {
            method: 'DELETE',
            headers: API_HEADERS(),
        });

        if (response.ok) {
            alert('Store deleted successfully!');
            loadStores();
            loadAnalytics();
        } else {
            alert('Failed to delete store');
        }
    } catch (error) {
        console.error('Error deleting store:', error);
        alert('Error deleting store');
    }
}

document.getElementById('storeForm').addEventListener('submit', async (e) => {
    e.preventDefault();

    const storeData = {
        name: document.getElementById('storeName').value,
        category_id: parseInt(document.getElementById('storeCategory').value),
        floor: document.getElementById('storeFloor').value,
        unit: document.getElementById('storeUnit').value,
        description: document.getElementById('storeDescription').value,
        status: document.getElementById('storeStatus') ? document.getElementById('storeStatus').value : 'open',
        mall_id: 1
    };

    try {
        const url = editMode
            ? `${BACKEND_URL}/api/admin/stores/${currentEditId}`
            : `${BACKEND_URL}/api/admin/stores`;

        const response = await fetch(url, {
            method: editMode ? 'PUT' : 'POST',
            headers: { ...API_HEADERS(), 'Content-Type': 'application/json' },
            body: JSON.stringify(storeData)
        });

        if (response.ok) {
            alert(editMode ? 'Store updated!' : 'Store created!');
            closeStoreModal();
            loadStores();
            loadAnalytics();
        } else {
            const data = await response.json();
            alert(data.error || 'Operation failed');
        }
    } catch (error) {
        console.error('Error saving store:', error);
        alert('Error saving store');
    }
});

// Load offers
async function loadOffers() {
    const tbody = document.querySelector('#offersTable tbody');
    if (!tbody) return;
    try {
        const response = await fetch(`${BACKEND_URL}/api/admin/offers`, { headers: API_HEADERS() });
        if (!response.ok) throw new Error(`Unable to load offers (${response.status})`);
        const data = await response.json();
        offers = Array.isArray(data.offers) ? data.offers : [];
        tbody.replaceChildren();

        if (offers.length === 0) {
            const row = document.createElement('tr');
            const cell = document.createElement('td');
            cell.colSpan = 7;
            cell.textContent = 'No offers have been created yet.';
            row.appendChild(cell);
            tbody.appendChild(row);
            return;
        }

        const today = new Date();
        today.setHours(0, 0, 0, 0);
        offers.forEach(offer => {
            const startDate = new Date(`${offer.start_date}T00:00:00`);
            const endDate = new Date(`${offer.end_date}T23:59:59`);
            const status = !offer.is_active
                ? 'Inactive'
                : startDate > today
                    ? 'Scheduled'
                    : endDate < today
                        ? 'Expired'
                        : 'Active';
            const row = document.createElement('tr');
            [
                offer.title,
                offer.store_name || 'N/A',
                startDate.toLocaleDateString(),
                endDate.toLocaleDateString(),
                offer.is_featured ? 'Yes' : 'No',
                status,
            ].forEach(value => {
                const cell = document.createElement('td');
                cell.textContent = value;
                row.appendChild(cell);
            });

            const actionsCell = document.createElement('td');
            const editButton = document.createElement('button');
            editButton.type = 'button';
            editButton.className = 'btn-edit';
            editButton.textContent = 'Edit';
            editButton.addEventListener('click', () => editOffer(offer.id));
            const deleteButton = document.createElement('button');
            deleteButton.type = 'button';
            deleteButton.className = 'btn-delete';
            deleteButton.textContent = 'Delete';
            deleteButton.addEventListener('click', () => deleteOffer(offer.id));
            actionsCell.append(editButton, deleteButton);
            row.appendChild(actionsCell);
            tbody.appendChild(row);
        });
    } catch (error) {
        console.error('Error loading offers:', error);
        tbody.replaceChildren();
        const row = document.createElement('tr');
        const cell = document.createElement('td');
        cell.colSpan = 7;
        cell.textContent = 'Unable to load offers. Please retry.';
        row.appendChild(cell);
        tbody.appendChild(row);
    }
}

// Offer Modal
function openOfferModal() {
    editMode = false;
    currentEditId = null;
    document.getElementById('offerModalTitle').textContent = 'Add Offer';
    document.getElementById('offerForm').reset();
    if (document.getElementById('offerFeatured')) document.getElementById('offerFeatured').checked = false;
    if (document.getElementById('offerActive')) document.getElementById('offerActive').checked = true;
    document.getElementById('offerModal').style.display = 'flex';
}

function editOffer(offerId) {
    const offer = offers.find(item => item.id === offerId);
    if (!offer) return;
    editMode = true;
    currentEditId = offerId;
    document.getElementById('offerModalTitle').textContent = 'Edit Offer';
    document.getElementById('offerStore').value = String(offer.store_id);
    document.getElementById('offerTitle').value = offer.title || '';
    document.getElementById('offerDescription').value = offer.description || '';
    document.getElementById('offerStartDate').value = offer.start_date || '';
    document.getElementById('offerEndDate').value = offer.end_date || '';
    if (document.getElementById('offerFeatured')) document.getElementById('offerFeatured').checked = Boolean(offer.is_featured);
    if (document.getElementById('offerActive')) document.getElementById('offerActive').checked = offer.is_active !== false;
    document.getElementById('offerModal').style.display = 'flex';
}

function closeOfferModal() {
    document.getElementById('offerModal').style.display = 'none';
}

async function deleteOffer(id) {
    if (!confirm('Are you sure you want to delete this offer?')) return;

    try {
        const response = await fetch(`${BACKEND_URL}/api/admin/offers/${id}`, {
            method: 'DELETE',
            headers: API_HEADERS(),
        });

        if (!response.ok) {
            const data = await response.json();
            throw new Error(data.error || 'Unable to delete offer');
        }
        alert('Offer deleted!');
        await loadOffers();
        loadAnalytics();
    } catch (error) {
        console.error('Error deleting offer:', error);
        alert(error.message || 'Unable to delete offer');
    }
}

document.getElementById('offerForm').addEventListener('submit', async (e) => {
    e.preventDefault();

    const offerData = {
        store_id: parseInt(document.getElementById('offerStore').value),
        title: document.getElementById('offerTitle').value,
        description: document.getElementById('offerDescription').value,
        start_date: document.getElementById('offerStartDate').value,
        end_date: document.getElementById('offerEndDate').value,
        is_featured: document.getElementById('offerFeatured') ? document.getElementById('offerFeatured').checked : false,
        is_active: document.getElementById('offerActive') ? document.getElementById('offerActive').checked : true
    };

    try {
        const url = editMode
            ? `${BACKEND_URL}/api/admin/offers/${currentEditId}`
            : `${BACKEND_URL}/api/admin/offers`;
        const response = await fetch(url, {
            method: editMode ? 'PUT' : 'POST',
            headers: { ...API_HEADERS(), 'Content-Type': 'application/json' },
            body: JSON.stringify(offerData)
        });

        if (response.ok) {
            alert(editMode ? 'Offer updated!' : 'Offer created!');
            closeOfferModal();
            loadOffers();
            loadAnalytics();
        } else {
            const data = await response.json();
            alert(data.error || 'Unable to save offer');
        }
    } catch (error) {
        console.error('Error creating offer:', error);
        alert(error.message || 'Unable to save offer');
    }
});

// Load events
async function loadEvents() {
    const tbody = document.querySelector('#eventsTable tbody');
    if (!tbody) return;
    try {
        const response = await fetch(`${BACKEND_URL}/api/admin/events`, { headers: API_HEADERS() });
        if (!response.ok) throw new Error(`Unable to load events (${response.status})`);
        const data = await response.json();
        events = Array.isArray(data.events) ? data.events : [];
        tbody.replaceChildren();

        if (events.length === 0) {
            const row = document.createElement('tr');
            const cell = document.createElement('td');
            cell.colSpan = 6;
            cell.textContent = 'No events have been created yet.';
            row.appendChild(cell);
            tbody.appendChild(row);
            return;
        }

        events.forEach(event => {
            const row = document.createElement('tr');
            const eventDate = new Date(event.event_date);
            const status = !event.is_active
                ? 'Inactive'
                : eventDate >= new Date()
                    ? 'Upcoming'
                    : 'Past';
            [
                event.name,
                event.description || '',
                Number.isNaN(eventDate.getTime()) ? '' : eventDate.toLocaleString(),
                event.location || '',
                status,
            ].forEach(value => {
                const cell = document.createElement('td');
                cell.textContent = value;
                row.appendChild(cell);
            });

            const actionsCell = document.createElement('td');
            const editButton = document.createElement('button');
            editButton.type = 'button';
            editButton.className = 'btn-edit';
            editButton.textContent = 'Edit';
            editButton.addEventListener('click', () => editEvent(event.id));
            const deleteButton = document.createElement('button');
            deleteButton.type = 'button';
            deleteButton.className = 'btn-delete';
            deleteButton.textContent = 'Delete';
            deleteButton.addEventListener('click', () => deleteEvent(event.id));
            actionsCell.append(editButton, deleteButton);
            row.appendChild(actionsCell);
            tbody.appendChild(row);
        });
    } catch (error) {
        console.error('Error loading events:', error);
        tbody.replaceChildren();
        const row = document.createElement('tr');
        const cell = document.createElement('td');
        cell.colSpan = 6;
        cell.textContent = 'Unable to load events. Please retry.';
        row.appendChild(cell);
        tbody.appendChild(row);
    }
}

// Event Modal
function openEventModal() {
    currentEventEditId = null;
    document.getElementById('eventModalTitle').textContent = 'Add Event';
    document.getElementById('eventForm').reset();
    document.getElementById('eventModal').style.display = 'flex';
}

function editEvent(eventId) {
    const event = events.find(item => item.id === eventId);
    if (!event) return;

    currentEventEditId = eventId;
    document.getElementById('eventModalTitle').textContent = 'Edit Event';
    document.getElementById('eventName').value = event.name || '';
    document.getElementById('eventDescription').value = event.description || '';
    document.getElementById('eventDate').value = event.event_date
        ? event.event_date.slice(0, 16)
        : '';
    document.getElementById('eventLocation').value = event.location || '';
    document.getElementById('eventModal').style.display = 'flex';
}

function closeEventModal() {
    document.getElementById('eventModal').style.display = 'none';
    currentEventEditId = null;
}

async function deleteEvent(id) {
    if (!confirm('Are you sure you want to delete this event?')) return;

    try {
        const response = await fetch(`${BACKEND_URL}/api/admin/events/${id}`, {
            method: 'DELETE',
            headers: API_HEADERS(),
        });

        if (!response.ok) throw new Error('Unable to delete event');
        await loadEvents();
    } catch (error) {
        console.error('Error deleting event:', error);
        alert(error.message || 'Unable to delete event');
    }
}

// Logout Modal Logic
function showLogoutModal() {
    document.getElementById('logoutModal').style.display = 'flex';
}

function closeLogoutModal() {
    document.getElementById('logoutModal').style.display = 'none';
}

async function confirmLogout() {
    if (window.logout) {
        // use the global logout function if available (which now clears auth and redirects to home)
        await window.logout();
    } else {
        localStorage.removeItem('token');
        localStorage.removeItem('user');
        localStorage.removeItem('userType');
        window.location.replace('index.html');
    }
}

document.getElementById('eventForm').addEventListener('submit', async (e) => {
    e.preventDefault();

    const eventData = {
        mall_id: 1,
        name: document.getElementById('eventName').value,
        description: document.getElementById('eventDescription').value,
        event_date: document.getElementById('eventDate').value,
        location: document.getElementById('eventLocation').value
    };

    try {
        const response = await fetch(
            currentEventEditId
                ? `${BACKEND_URL}/api/admin/events/${currentEventEditId}`
                : `${BACKEND_URL}/api/admin/events`,
            {
            method: currentEventEditId ? 'PUT' : 'POST',
            headers: { ...API_HEADERS(), 'Content-Type': 'application/json' },
            body: JSON.stringify(eventData)
        });

        const data = await response.json();
        if (!response.ok) throw new Error(data.error || 'Unable to save event');
        closeEventModal();
        await loadEvents();
    } catch (error) {
        console.error('Error creating event:', error);
        alert(error.message || 'Unable to save event');
    }
});

// Utility function for debounce
function debounce(func, wait) {
    let timeout;
    return function executedFunction(...args) {
        const later = () => {
            clearTimeout(timeout);
            func(...args);
        };
        clearTimeout(timeout);
        timeout = setTimeout(later, wait);
    };
}

// Admin AI BI Assistant chat messaging function
async function sendAdminAIChatMessage() {
    const input = document.getElementById('aiChatInput');
    const message = input.value.trim();
    if (!message) return;

    input.value = '';

    const chatMessages = document.getElementById('aiChatMessages');
    
    // Add user message
    const userMsgDiv = document.createElement('div');
    userMsgDiv.style.cssText = 'background: #9B7BC7; color: white; padding: 12px 16px; border-radius: 12px; max-width: 80%; align-self: flex-end; line-height: 1.5; font-size: 14px; box-shadow: 0 1px 2px rgba(0,0,0,0.05); margin-bottom: 5px;';
    userMsgDiv.textContent = message;
    chatMessages.appendChild(userMsgDiv);
    
    // Scroll to bottom
    chatMessages.scrollTop = chatMessages.scrollHeight;

    // Add typing indicator
    const typingDiv = document.createElement('div');
    typingDiv.style.cssText = 'background: #efe7f7; color: #666; padding: 12px 16px; border-radius: 12px; max-width: 80%; align-self: flex-start; line-height: 1.5; font-size: 14px; font-style: italic; margin-bottom: 5px;';
    typingDiv.textContent = 'Thinking...';
    chatMessages.appendChild(typingDiv);
    chatMessages.scrollTop = chatMessages.scrollHeight;

    try {
        const response = await fetch(`${BACKEND_URL}/api/admin/ai/chat`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${localStorage.getItem('token')}`
            },
            body: JSON.stringify({ message: message })
        });

        if (chatMessages.contains(typingDiv)) {
            chatMessages.removeChild(typingDiv);
        }

        if (!response.ok) {
            const errData = await response.json();
            throw new Error(errData.error || errData.msg || 'Failed to get response');
        }

        const data = await response.json();
        
        // Add agent message
        const agentMsgDiv = document.createElement('div');
        agentMsgDiv.style.cssText = 'background: #efe7f7; color: #333; padding: 12px 16px; border-radius: 12px; max-width: 80%; align-self: flex-start; line-height: 1.5; font-size: 14px; box-shadow: 0 1px 2px rgba(0,0,0,0.05); margin-bottom: 5px;';
        
        // Escape first, then apply safe formatting
        let formattedAnswer = escapeHtml(data.answer || '')
            .replace(/\n/g, '<br>')
            .replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>')
            .replace(/^- (.*?)(?:<br>|$)/gm, '• $1<br>');

        agentMsgDiv.innerHTML = formattedAnswer;

        // Add collapsed debug tools details
        if (data.tools_used && data.tools_used.length > 0) {
            const debugDiv = document.createElement('div');
            debugDiv.style.cssText = 'font-size: 11px; color: #888; margin-top: 5px; border-top: 1px dashed #ddd; padding-top: 5px;';
            debugDiv.innerHTML = `<strong>Tools called:</strong> ${escapeHtml(data.tools_used.join(', '))} (Confidence: ${escapeHtml(data.confidence)})`;
            agentMsgDiv.appendChild(debugDiv);
        }
        
        chatMessages.appendChild(agentMsgDiv);

    } catch (error) {
        if (chatMessages.contains(typingDiv)) {
            chatMessages.removeChild(typingDiv);
        }
        const errorDiv = document.createElement('div');
        errorDiv.style.cssText = 'background: #FEE2E2; color: #991B1B; padding: 12px 16px; border-radius: 12px; max-width: 80%; align-self: flex-start; line-height: 1.5; font-size: 14px; margin-bottom: 5px;';
        errorDiv.textContent = `Error: ${error.message}`;
        chatMessages.appendChild(errorDiv);
    }
    
    chatMessages.scrollTop = chatMessages.scrollHeight;
}


// Initialize
document.addEventListener('DOMContentLoaded', () => {
    checkAuth();
    loadCategories();
    const userSearch = document.getElementById('userSearch');
    const userStatusFilter = document.getElementById('userStatusFilter');
    if (userSearch) {
        userSearch.addEventListener('input', debounce(() => {
            userPage = 1;
            loadUsers();
        }, 250));
    }
    if (userStatusFilter) {
        userStatusFilter.addEventListener('change', () => {
            userPage = 1;
            loadUsers();
        });
    }
    const accountActionForm = document.getElementById('customerAccountActionForm');
    if (accountActionForm) {
        accountActionForm.addEventListener('submit', submitCustomerAccountAction);
    }
    const facilityForm = document.getElementById('facilityForm');
    if (facilityForm) {
        facilityForm.addEventListener('submit', submitFacility);
    }
    setInterval(() => {
        loadLiveStats();
        if (document.getElementById('users-tab')?.classList.contains('active')) {
            loadUsers();
        }
    }, 30000);
});


// RESTORED FUNCTIONS FROM PHASE 2
async function loadUsers() {
    const tbody = document.querySelector('#usersTable tbody');
    if (!tbody) return;

    try {
        const search = document.getElementById('userSearch')?.value || '';
        const status = document.getElementById('userStatusFilter')?.value || 'all';
        const params = new URLSearchParams({
            search,
            status,
            page: String(userPage),
            per_page: '20',
        });
        const response = await fetch(`${BACKEND_URL}/api/admin/users?${params}`, {
            headers: API_HEADERS(),
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.error || 'Unable to load customer accounts');

        const stats = data.stats || {};
        document.getElementById('userTotalCount').textContent =
            Number(stats.total_users || 0).toLocaleString();
        document.getElementById('userLoggedInCount').textContent =
            Number(stats.currently_logged_in || 0).toLocaleString();
        document.getElementById('userActiveCount').textContent =
            Number(stats.active_accounts || 0).toLocaleString();
        document.getElementById('userBlockedCount').textContent =
            Number(stats.blocked_accounts || 0).toLocaleString();

        userPages = Math.max(1, Number(data.pages || 1));
        userAccountsById = new Map((data.users || []).map(user => [user.id, user]));
        tbody.replaceChildren();
        if (!data.users || data.users.length === 0) {
            const row = document.createElement('tr');
            const cell = document.createElement('td');
            cell.colSpan = 7;
            cell.textContent = 'No customer accounts found.';
            row.appendChild(cell);
            tbody.appendChild(row);
        } else {
            data.users.forEach(user => {
                const row = document.createElement('tr');
                const nameCell = document.createElement('td');
                nameCell.textContent = user.name || '';
                const emailCell = document.createElement('td');
                emailCell.textContent = user.email || '';
                const createdCell = document.createElement('td');
                createdCell.textContent = formatUserDate(user.created_at);
                const lastLoginCell = document.createElement('td');
                lastLoginCell.textContent = formatUserDate(user.last_login) || 'Never';

                const statusCell = document.createElement('td');
                const status = user.account_status || (user.is_active ? 'active' : 'blocked');
                const statusBadge = document.createElement('span');
                statusBadge.className = `status-badge status-${status}`;
                statusBadge.textContent = status.charAt(0).toUpperCase() + status.slice(1);
                statusCell.appendChild(statusBadge);

                const sessionCell = document.createElement('td');
                const sessionBadge = document.createElement('span');
                sessionBadge.className = `session-badge${user.is_logged_in ? ' online' : ''}`;
                sessionBadge.textContent = user.is_logged_in ? 'Logged in' : 'Not logged in';
                sessionCell.appendChild(sessionBadge);

                const actionsCell = document.createElement('td');
                const actions = document.createElement('div');
                actions.className = 'user-row-actions';
                if (user.is_active) {
                    actions.append(
                        createAccountActionButton(user, 'block', 'Block'),
                        createAccountActionButton(user, 'suspend', 'Suspend'),
                    );
                } else {
                    actions.append(createAccountActionButton(user, 'unblock', 'Unblock'));
                }
                actionsCell.appendChild(actions);
                row.append(nameCell, emailCell, createdCell, lastLoginCell, statusCell, sessionCell, actionsCell);
                tbody.appendChild(row);
            });
        }

        const start = data.total ? (data.current_page - 1) * 20 + 1 : 0;
        const end = Math.min(data.current_page * 20, data.total || 0);
        document.getElementById('userPageInfo').textContent =
            `Showing ${start}-${end} of ${Number(data.total || 0).toLocaleString()} customer accounts`;
        document.getElementById('userPreviousPage').disabled = userPage <= 1;
        document.getElementById('userNextPage').disabled = userPage >= userPages;
    } catch (error) {
        console.error('Error loading users:', error);
        tbody.replaceChildren();
        const row = document.createElement('tr');
        const cell = document.createElement('td');
        cell.colSpan = 7;
        cell.textContent = error.message || 'Failed to load customer accounts.';
        row.appendChild(cell);
        tbody.appendChild(row);
    }
}

function formatUserDate(value) {
    if (!value) return '';
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? '' : date.toLocaleString();
}

function createAccountActionButton(user, action, label) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'btn-secondary';
    button.textContent = label;
    button.addEventListener('click', () => openCustomerAccountAction(user.id, action));
    return button;
}

function changeUserPage(offset) {
    const nextPage = userPage + offset;
    if (nextPage < 1 || nextPage > userPages) return;
    userPage = nextPage;
    loadUsers();
}

function openCustomerAccountAction(userId, action) {
    const user = userAccountsById.get(userId);
    if (!user) return;
    activeUserActionId = userId;
    const modal = document.getElementById('customerAccountActionModal');
    const actionSelect = document.getElementById('customerAccountAction');
    const reasonInput = document.getElementById('customerAccountActionReason');
    const error = document.getElementById('customerAccountActionError');
    actionSelect.replaceChildren();

    const actions = user.is_active
        ? [['block', 'Block account'], ['suspend', 'Suspend account']]
        : [['unblock', 'Unblock account']];
    actions.forEach(([value, label]) => {
        const option = document.createElement('option');
        option.value = value;
        option.textContent = label;
        actionSelect.appendChild(option);
    });
    actionSelect.value = action;
    document.getElementById('customerAccountActionTitle').textContent =
        action === 'unblock' ? 'Confirm account reactivation' : 'Confirm account restriction';
    document.getElementById('customerAccountActionTarget').textContent =
        `${user.name} (${user.email})`;
    reasonInput.value = '';
    error.textContent = '';
    modal.style.display = 'flex';
    reasonInput.focus();
}

function closeCustomerAccountActionModal() {
    document.getElementById('customerAccountActionModal').style.display = 'none';
    activeUserActionId = null;
}

async function submitCustomerAccountAction(event) {
    event.preventDefault();
    if (activeUserActionId === null) return;

    const action = document.getElementById('customerAccountAction').value;
    const reason = document.getElementById('customerAccountActionReason').value.trim();
    const errorElement = document.getElementById('customerAccountActionError');
    const actionLabel = action === 'unblock' ? 'unblock' : action;
    if (reason.length < 5 || reason.length > 500) {
        errorElement.textContent = 'Enter a reason between 5 and 500 characters.';
        return;
    }
    if (!window.confirm(`Confirm ${actionLabel} for this customer account?`)) return;

    const submitButton = event.target.querySelector('[type="submit"]');
    submitButton.disabled = true;
    errorElement.textContent = '';
    try {
        const response = await fetch(`${BACKEND_URL}/api/admin/users/${activeUserActionId}`, {
            method: 'PUT',
            headers: { ...API_HEADERS(), 'Content-Type': 'application/json' },
            body: JSON.stringify({ action, reason }),
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.error || 'Unable to update account status');
        closeCustomerAccountActionModal();
        await loadUsers();
    } catch (error) {
        errorElement.textContent = error.message || 'Failed to update customer account.';
    } finally {
        submitButton.disabled = false;
    }
}

async function loadChats() {
    try {
        const response = await fetch(`${BACKEND_URL}/api/admin/chats`, { headers: API_HEADERS() });
        if (!response.ok) throw new Error('Unable to load chat history');
        const data = await response.json();

        const tbody = document.querySelector('#chatsTable tbody');
        if (!tbody) return;
        if (!data.sessions || data.sessions.length === 0) {
            tbody.innerHTML = '<tr><td colspan="5" class="text-center">No conversations found for this period.</td></tr>';
            return;
        }
        tbody.innerHTML = data.sessions.map(session => `
            <tr>
                <td>${escapeHtml(String(session.session_id).substring(0, 8))}...</td>
                <td>${new Date(session.created_at).toLocaleString()}</td>
                <td>${Number(session.message_count) || 0}</td>
                <td class="text-truncate" style="max-width: 200px;">${escapeHtml(session.last_message || 'N/A')}</td>
                <td>
                    <button class="btn-sm btn-primary" onclick="viewChat('${session.id}')">View</button>
                </td>
            </tr>
        `).join('');
    } catch (error) {
        console.error('Error loading chats:', error);
        const tbody = document.querySelector('#chatsTable tbody');
        if (tbody) tbody.innerHTML = '<tr><td colspan="5" class="text-center">Failed to load chat history.</td></tr>';
    }
}

function escapeHtml(value) {
    return String(value).replace(/[&<>"']/g, character => ({
        '&': '&amp;',
        '<': '&lt;',
        '>': '&gt;',
        '"': '&quot;',
        "'": '&#39;'
    })[character]);
}

async function viewChat(sessionId) {
    const modal = document.getElementById('chatDetailModal');
    const messagesContainer = document.getElementById('chatDetailMessages');
    if (!modal || !messagesContainer) return;
    messagesContainer.textContent = 'Loading conversation...';
    modal.style.display = 'flex';
    try {
        const response = await fetch(`${BACKEND_URL}/api/admin/chats/${encodeURIComponent(sessionId)}`, {
            headers: API_HEADERS()
        });
        if (!response.ok) throw new Error('Unable to load this conversation');
        const data = await response.json();
        messagesContainer.textContent = '';
        if (!data.messages || data.messages.length === 0) {
            messagesContainer.textContent = 'This conversation has no messages.';
            return;
        }
        data.messages.forEach(message => {
            const item = document.createElement('div');
            item.style.cssText = 'padding:12px 16px;border-radius:8px;background:var(--bg-main);';
            const heading = document.createElement('strong');
            heading.textContent = `${message.role === 'user' ? 'Customer' : 'MallBuddy'} · ${new Date(message.timestamp).toLocaleString()}`;
            const body = document.createElement('p');
            body.style.cssText = 'margin-top:8px;white-space:pre-wrap;';
            body.textContent = message.message;
            item.append(heading, body);
            messagesContainer.appendChild(item);
        });
    } catch (error) {
        messagesContainer.textContent = error.message;
    }
}

function closeChatDetail() {
    const modal = document.getElementById('chatDetailModal');
    if (modal) modal.style.display = 'none';
}

async function loadFeedback() {
    const tbody = document.querySelector('#feedbackTable tbody');
    if (!tbody) return;
    try {
        const response = await fetch(`${BACKEND_URL}/api/admin/feedback`, { headers: API_HEADERS() });
        const data = await response.json();
        if (!response.ok) throw new Error(data.error || 'Unable to load feedback');
        tbody.replaceChildren();
        if (!data.feedback || data.feedback.length === 0) {
            const row = document.createElement('tr');
            const cell = document.createElement('td');
            cell.colSpan = 5;
            cell.textContent = 'No customer feedback found.';
            row.appendChild(cell);
            tbody.appendChild(row);
            return;
        }
        data.feedback.forEach(feedback => {
            const row = document.createElement('tr');
            [feedback.type, feedback.message, formatUserDate(feedback.created_at), feedback.status]
                .forEach(value => {
                    const cell = document.createElement('td');
                    cell.textContent = value || '';
                    row.appendChild(cell);
                });
            const actions = document.createElement('td');
            const button = document.createElement('button');
            button.type = 'button';
            button.className = 'btn-secondary';
            button.textContent = feedback.status === 'resolved' ? 'Reopen' : 'Mark resolved';
            button.addEventListener('click', () => updateFeedbackStatus(
                feedback.id,
                feedback.status === 'resolved' ? 'open' : 'resolved',
            ));
            actions.appendChild(button);
            row.appendChild(actions);
            tbody.appendChild(row);
        });
    } catch (error) {
        const row = document.createElement('tr');
        const cell = document.createElement('td');
        cell.colSpan = 5;
        cell.textContent = error.message || 'Failed to load feedback.';
        row.replaceChildren(cell);
        tbody.replaceChildren(row);
    }
}

async function updateFeedbackStatus(feedbackId, status) {
    try {
        const response = await fetch(`${BACKEND_URL}/api/admin/feedback/${feedbackId}`, {
            method: 'PUT',
            headers: { ...API_HEADERS(), 'Content-Type': 'application/json' },
            body: JSON.stringify({ status }),
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.error || 'Unable to update feedback');
        await loadFeedback();
    } catch (error) {
        window.alert(error.message || 'Failed to update feedback.');
    }
}

async function loadLogs() {
    const tbody = document.querySelector('#logsTable tbody');
    if (!tbody) return;
    try {
        const response = await fetch(`${BACKEND_URL}/api/admin/audit-logs`, { headers: API_HEADERS() });
        const data = await response.json();
        if (!response.ok) throw new Error(data.error || 'Unable to load audit logs');
        tbody.replaceChildren();
        if (!data.logs || data.logs.length === 0) {
            const row = document.createElement('tr');
            const cell = document.createElement('td');
            cell.colSpan = 5;
            cell.textContent = 'No audit activity recorded.';
            row.appendChild(cell);
            tbody.appendChild(row);
            return;
        }
        data.logs.forEach(log => {
            const row = document.createElement('tr');
            [
                formatUserDate(log.timestamp),
                log.admin_email || 'Admin',
                log.action,
                `${log.entity_type}${log.entity_id ? ` #${log.entity_id}` : ''}`,
                JSON.stringify(log.details || {}),
            ].forEach(value => {
                const cell = document.createElement('td');
                cell.textContent = value || '';
                row.appendChild(cell);
            });
            tbody.appendChild(row);
        });
    } catch (error) {
        const row = document.createElement('tr');
        const cell = document.createElement('td');
        cell.colSpan = 5;
        cell.textContent = error.message || 'Failed to load audit logs.';
        row.replaceChildren(cell);
        tbody.replaceChildren(row);
    }
}

let facilitiesList = [];
let currentFacilityEditId = null;

async function loadFacilities() {
    try {
        const response = await fetch(`${BACKEND_URL}/api/admin/facilities`, { headers: API_HEADERS() });
        if (!response.ok) throw new Error('Unable to load facilities');
        const data = await response.json();
        facilitiesList = data.facilities || [];

        const tbody = document.querySelector('#facilitiesTable tbody');
        if (!facilitiesList.length) {
            tbody.innerHTML = '<tr><td colspan="5" style="color:var(--text-secondary)">No facilities created yet.</td></tr>';
            return;
        }
        tbody.innerHTML = facilitiesList.map(f => `
            <tr>
                <td>${escapeHtml(f.name)}</td>
                <td>${escapeHtml(f.type)}</td>
                <td>Floor ${escapeHtml(f.floor || 'N/A')} ${f.unit ? '- ' + escapeHtml(f.unit) : ''}</td>
                <td>${f.is_active ? 'Active' : 'Inactive'}</td>
                <td>
                    <button class="btn-edit" onclick="editFacility(${Number(f.id)})">Edit</button>
                    <button class="btn-delete" onclick="deleteFacility(${Number(f.id)})">Delete</button>
                </td>
            </tr>
        `).join('');
    } catch (error) {
        console.error('Error loading facilities:', error);
    }
}

function openFacilityModal() {
    currentFacilityEditId = null;
    document.getElementById('facilityModalTitle').textContent = 'Add Facility';
    document.getElementById('facilityForm').reset();
    document.getElementById('facilityFormError').textContent = '';
    document.getElementById('facilityModal').style.display = 'flex';
}

function editFacility(id) {
    const facility = facilitiesList.find(f => f.id === id);
    if (!facility) return;
    currentFacilityEditId = id;
    document.getElementById('facilityModalTitle').textContent = 'Edit Facility';
    document.getElementById('facilityName').value = facility.name || '';
    document.getElementById('facilityType').value = facility.type || 'other';
    document.getElementById('facilityFloor').value = facility.floor || '';
    document.getElementById('facilityUnit').value = facility.unit || '';
    document.getElementById('facilityDescription').value = facility.description || '';
    document.getElementById('facilityFormError').textContent = '';
    document.getElementById('facilityModal').style.display = 'flex';
}

function closeFacilityModal() {
    document.getElementById('facilityModal').style.display = 'none';
    currentFacilityEditId = null;
}

async function submitFacility(event) {
    event.preventDefault();
    const errorElement = document.getElementById('facilityFormError');
    const submitButton = event.target.querySelector('[type="submit"]');
    submitButton.disabled = true;
    errorElement.textContent = '';
    try {
        const url = currentFacilityEditId
            ? `${BACKEND_URL}/api/admin/facilities/${currentFacilityEditId}`
            : `${BACKEND_URL}/api/admin/facilities`;
        const response = await fetch(url, {
            method: currentFacilityEditId ? 'PUT' : 'POST',
            headers: { ...API_HEADERS(), 'Content-Type': 'application/json' },
            body: JSON.stringify({
                mall_id: 1,
                name: document.getElementById('facilityName').value.trim(),
                type: document.getElementById('facilityType').value,
                floor: document.getElementById('facilityFloor').value.trim(),
                unit: document.getElementById('facilityUnit').value.trim(),
                description: document.getElementById('facilityDescription').value.trim(),
            }),
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.error || 'Unable to save facility');
        closeFacilityModal();
        await loadFacilities();
    } catch (error) {
        errorElement.textContent = error.message || 'Failed to save facility.';
    } finally {
        submitButton.disabled = false;
    }
}

async function deleteFacility(id) {
    if (!confirm('Are you sure?')) return;
    try {
        const response = await fetch(`${BACKEND_URL}/api/admin/facilities/${id}`, {
            method: 'DELETE',
            headers: API_HEADERS(),
        });
        if (response.ok) loadFacilities();
    } catch (error) {
        console.error('Error:', error);
    }
}


