/**
 * 台股飆股必勝方程式 PWA — 主應用程式控制器
 */
import { INITIAL_STOCKS, fetchTwseLivePrices } from './data.js';
import { STRATEGY_PRESETS, evaluateStock, calculateRiskPosition, roundTwTick } from './formula.js';
import {
  renderSparklineSVG,
  renderDetailPriceChartSVG,
  renderGaugeSVG,
  renderRadarSVG,
  renderEquityCurveSVG,
  renderRotationQuadrantSVG
} from './charts.js';
import {
  generateTaiwanMarketDataset,
  runStrategyBacktest,
  runRealCsvBacktest,
  STRATEGY_VERSIONS
} from './backtest.js';

const STORAGE_KEYS = {
  stocks: 'tw_superstock_stocks_v1',
  watchlist: 'tw_superstock_watchlist_v1',
  notes: 'tw_superstock_notes_v1',
  positions: 'tw_superstock_positions_v1',
  weights: 'tw_superstock_weights_v1',
  theme: 'tw_superstock_theme_v1',
  checklist: 'tw_superstock_checklist_v1',
  proxyUrl: 'tw_superstock_proxy_url_v1'
};

// ==================== Application State ====================
const state = {
  view: 'screener',
  stocks: loadJSON(STORAGE_KEYS.stocks, INITIAL_STOCKS),
  watchlist: loadJSON(STORAGE_KEYS.watchlist, ['6782', '3017', '2059', '2330']),
  notes: loadJSON(STORAGE_KEYS.notes, {
    '6782': '矽水膠彩拋爆單＋11月營收創高，沿月線續抱。',
    '3017': 'AI 液冷散熱主力受惠，投信連買守穩 5MA。',
    '2059': '毛利率創高、籌碼高度集中，沿十日線波段操作。'
  }),
  positions: loadJSON(STORAGE_KEYS.positions, {
    '6782': { buyPrice: 255, lots: 1 }
  }),
  weights: loadJSON(STORAGE_KEYS.weights, { ...STRATEGY_PRESETS.allround.weights }),
  preset: 'allround',
  filters: {
    search: '',
    sector: 'all',
    grade: 'all',
    sortBy: 'score',
    sniperOnly: false,
    pullbackOnly: false
  },
  backtestSeed: 202603,
  backtestDataset: null,
  sectorRotation: [],
  dynamicDarkHorses: [],
  podcastTrends: { hotTopics: [], episodes: [] },
  signalHistory: null,
  dailyUpdatedAt: '',
  drawerCode: null,
  deferredInstallPrompt: null
};

// ==================== Helpers ====================
function loadJSON(key, fallback) {
  try {
    const raw = localStorage.getItem(key);
    if (!raw) return structuredClone(fallback);
    return JSON.parse(raw);
  } catch {
    return structuredClone(fallback);
  }
}

function saveJSON(key, value) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // Ignore quota errors in private browsing
  }
}

function escapeHTML(str) {
  return String(str ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function sanitizeExternalUrl(raw) {
  try {
    const parsed = new URL(String(raw || '').trim());
    if (parsed.protocol === 'https:' || parsed.protocol === 'http:') {
      return parsed.href;
    }
  } catch {
    // Invalid URL
  }
  return '';
}

function formatPrice(val) {
  const n = Number(val);
  if (!Number.isFinite(n)) return '0';
  return n >= 100 ? n.toFixed(1).replace(/\.0$/, '') : n.toFixed(2);
}

function formatPct(val) {
  const n = Number(val);
  if (!Number.isFinite(n)) return '0.00%';
  return `${n > 0 ? '+' : ''}${n.toFixed(2)}%`;
}

function formatMoney(val) {
  const n = Math.round(Number(val) || 0);
  return `NT$ ${n.toLocaleString('zh-TW')}`;
}

let toastTimer = null;
function showToast(message) {
  const el = document.getElementById('toast');
  if (!el) return;
  el.textContent = message;
  el.classList.remove('hidden');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.add('hidden'), 2800);
}

function getNormalizedWeights() {
  const { fundamental, chips, technical } = state.weights;
  const total = fundamental + chips + technical || 100;
  return {
    fundamental: Math.round((fundamental / total) * 100),
    chips: Math.round((chips / total) * 100),
    technical: 100 - Math.round((fundamental / total) * 100) - Math.round((chips / total) * 100)
  };
}

// ==================== Theme Management ====================
function initTheme() {
  const saved = localStorage.getItem(STORAGE_KEYS.theme);
  const prefersDark = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
  const theme = saved || (prefersDark ? 'dark' : 'light');
  applyTheme(theme);
}

function applyTheme(theme) {
  document.documentElement.setAttribute('data-theme', theme);
  localStorage.setItem(STORAGE_KEYS.theme, theme);
  const moon = document.querySelector('.icon-moon');
  const sun = document.querySelector('.icon-sun');
  if (moon && sun) {
    moon.classList.toggle('hidden', theme === 'dark');
    sun.classList.toggle('hidden', theme !== 'dark');
  }
  const metaTheme = document.querySelector('meta[name="theme-color"]');
  if (metaTheme) {
    metaTheme.setAttribute('content', theme === 'dark' ? '#111316' : '#14171A');
  }
}

// ==================== View Routing ====================
function switchView(viewName) {
  const validViews = ['screener', 'rotation', 'analyzer', 'backtest', 'calculator', 'watchlist'];
  const target = validViews.includes(viewName) ? viewName : 'screener';
  state.view = target;

  document.querySelectorAll('.view').forEach((sec) => {
    sec.classList.toggle('active', sec.id === `view-${target}`);
  });

  document.querySelectorAll('[data-view]').forEach((btn) => {
    btn.classList.toggle('active', btn.dataset.view === target);
  });

  if (window.location.hash !== `#${target}`) {
    history.replaceState(null, '', `#${target}`);
  }

  if (target === 'watchlist') renderWatchlist();
  if (target === 'analyzer') runAnalyzer();
  if (target === 'calculator') runCalculator();
  if (target === 'backtest') renderBacktestLab();
  if (target === 'rotation') renderRotationView();
  window.scrollTo({ top: 0, behavior: 'smooth' });
}

// ==================== Watchlist Helpers ====================
function isWatched(code) {
  return state.watchlist.includes(code);
}

function toggleWatchlist(code) {
  const idx = state.watchlist.indexOf(code);
  if (idx >= 0) {
    state.watchlist.splice(idx, 1);
    showToast(`已從自選追蹤移除 ${code}`);
  } else {
    state.watchlist.unshift(code);
    showToast(`已將 ${code} 加入自選追蹤`);
  }
  saveJSON(STORAGE_KEYS.watchlist, state.watchlist);
  updateWatchlistBadges();
  renderScreener();
  if (state.view === 'watchlist') renderWatchlist();
  if (state.drawerCode === code) updateDrawerStarBtn(code);
}

function updateWatchlistBadges() {
  const count = state.watchlist.length;
  const desk = document.getElementById('watchlist-count-desktop');
  const mob = document.getElementById('watchlist-count-mobile');
  if (desk) desk.textContent = String(count);
  if (mob) mob.textContent = String(count);
}

// ==================== Screener View ====================
function populateSectorFilter() {
  const select = document.getElementById('filter-sector');
  if (!select) return;
  const current = select.value;
  const sectors = Array.from(new Set(state.stocks.map((s) => s.sector))).sort();
  select.innerHTML = `<option value="all">全部族群 (${sectors.length})</option>` +
    sectors.map((sec) => `<option value="${escapeHTML(sec)}">${escapeHTML(sec)}</option>`).join('');
  if (sectors.includes(current)) select.value = current;
}

function populateAnalyzerPresetSelect() {
  const select = document.getElementById('analyzer-preset-select');
  if (!select) return;
  select.innerHTML = `<option value="">— 快速載入雷達標的 —</option>` +
    state.stocks
      .map((s) => `<option value="${escapeHTML(s.code)}">${escapeHTML(s.code)} ${escapeHTML(s.name)}（${escapeHTML(s.sector)}）</option>`)
      .join('');
}

function syncWeightSlidersUI() {
  const norm = getNormalizedWeights();
  document.getElementById('weight-fundamental').value = state.weights.fundamental;
  document.getElementById('weight-chips').value = state.weights.chips;
  document.getElementById('weight-technical').value = state.weights.technical;

  document.getElementById('weight-fundamental-val').textContent = `${norm.fundamental}%`;
  document.getElementById('weight-chips-val').textContent = `${norm.chips}%`;
  document.getElementById('weight-technical-val').textContent = `${norm.technical}%`;

  document.querySelectorAll('[data-preset]').forEach((btn) => {
    btn.classList.toggle('active', btn.dataset.preset === state.preset);
  });
}

function renderScreener() {
  const tbody = document.getElementById('screener-tbody');
  const emptyEl = document.getElementById('screener-empty');
  if (!tbody) return;

  const evaluated = state.stocks.map((stock) => ({
    stock,
    evalResult: evaluateStock(stock, state.weights)
  }));

  const q = state.filters.search.trim().toLowerCase();
  const filtered = evaluated.filter(({ stock, evalResult }) => {
    if (q) {
      const hay = `${stock.code} ${stock.name} ${stock.sector}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    if (state.filters.sector !== 'all' && stock.sector !== state.filters.sector) {
      return false;
    }
    if (state.filters.grade === 'S' && evalResult.totalScore < 85) return false;
    if (state.filters.grade === 'A' && evalResult.totalScore < 75) return false;
    if (state.filters.grade === 'B' && evalResult.totalScore < 65) return false;
    if (state.filters.sniperOnly && !evalResult.isSniperQualified) return false;
    if (state.filters.pullbackOnly && !evalResult.isPullbackSignal) return false;
    return true;
  });

  filtered.sort((a, b) => {
    switch (state.filters.sortBy) {
      case 'changePct':
        return b.stock.changePct - a.stock.changePct;
      case 'revYoY':
        return b.stock.revYoY - a.stock.revYoY;
      case 'trustBuyDays':
        return b.stock.trustBuyDays - a.stock.trustBuyDays;
      case 'volRatio':
        return b.stock.volRatio - a.stock.volRatio;
      case 'score':
      default:
        return b.evalResult.totalScore - a.evalResult.totalScore;
    }
  });

  // Update summary KPI strip
  const sCount = filtered.filter((x) => x.evalResult.totalScore >= 85).length;
  const aCount = filtered.filter((x) => x.evalResult.totalScore >= 75 && x.evalResult.totalScore < 85).length;
  const avgScore = filtered.length
    ? filtered.reduce((acc, x) => acc + x.evalResult.totalScore, 0) / filtered.length
    : 0;

  document.getElementById('stat-total-count').textContent = String(filtered.length);
  document.getElementById('stat-s-count').textContent = String(sCount);
  document.getElementById('stat-a-count').textContent = String(aCount);
  document.getElementById('stat-avg-score').textContent = avgScore.toFixed(1);

  if (filtered.length === 0) {
    tbody.innerHTML = '';
    emptyEl.classList.remove('hidden');
    return;
  }

  emptyEl.classList.add('hidden');
  tbody.innerHTML = filtered
    .map(({ stock, evalResult }) => {
      const watched = isWatched(stock.code);
      const isUp = stock.changePct > 0;
      const isDown = stock.changePct < 0;
      const pctClass = isUp ? 'pct-up' : isDown ? 'pct-down' : 'pct-flat';
      const priceColor = isUp ? 'text-up' : isDown ? 'text-down' : '';
      const revClass = stock.revYoY >= 20 ? 'text-up' : stock.revYoY < 0 ? 'text-down' : '';
      const { fundamental, chips, technical } = evalResult.pillarScores;
      const sniperBadge = evalResult.isSniperQualified ? '<span class="sniper-tag">V6狙擊</span>' : '';
      const vcpBadge = evalResult.isVcpSignal ? '<span class="vcp-tag">⚡VCP收縮</span>' : '';
      const pullbackBadge = evalResult.isPullbackSignal ? '<span class="pullback-tag">黃金回測</span>' : '';
      const revAccelBadge = evalResult.isRevAccelerating ? '<span class="accel-tag">營收加速</span>' : '';
      const newHighBadge = stock.newHigh60d ? '<span class="newhigh-tag">創60日新高</span>' : '';
      const rsBadge =
        Number.isFinite(Number(stock.rsRating)) && Number(stock.rsRating) >= 75
          ? `<span class="rs-tag mono">RS ${stock.rsRating}</span>`
          : '';
      const ep = evalResult.entryPlan;
      let entryHintHtml = '';
      if (ep) {
        const epCls =
          ep.status === 'in_zone' || ep.status === 'breakout'
            ? 'entry-inline-good'
            : ep.status === 'overheated'
              ? 'entry-inline-hot'
              : ep.status === 'avoid'
                ? 'entry-inline-avoid'
                : 'entry-inline-wait';
        const shortTag =
          ep.status === 'in_zone'
            ? ep.strategyType === 'vcp'
              ? '⚡ VCP買區'
              : '🟢 買區內'
            : ep.status === 'breakout'
              ? '🔵 突破買區'
              : ep.status === 'overheated'
                ? '🔴 勿追高'
                : ep.status === 'avoid'
                  ? '⚪ 破月線'
                  : '🟡 等回測';
        entryHintHtml = `<span class="entry-zone-inline ${epCls}">${shortTag} ${formatPrice(ep.entryLow)}~${formatPrice(ep.entryHigh)}</span>`;
      }

      return `
        <tr data-code="${escapeHTML(stock.code)}">
          <td class="col-star">
            <button
              type="button"
              class="star-btn ${watched ? 'starred' : ''}"
              data-star="${escapeHTML(stock.code)}"
              aria-label="${watched ? '移除自選' : '加入自選'}"
            >${watched ? '★' : '☆'}</button>
          </td>
          <td>
            <div class="stock-identity">
              <div class="stock-name-row">
                <span class="stock-code">${escapeHTML(stock.code)}</span>
                <span class="stock-name">${escapeHTML(stock.name)}</span>
                ${sniperBadge}${vcpBadge}${pullbackBadge}${revAccelBadge}${newHighBadge}${rsBadge}
              </div>
              <div class="stock-sub-row">
                <span class="stock-sector">${escapeHTML(stock.sector)}</span>
                ${entryHintHtml}
              </div>
            </div>
          </td>
          <td class="num">
            <div class="price-cell">
              <span class="price-main mono ${priceColor}">${formatPrice(stock.price)}</span>
              <span class="pct-pill ${pctClass}">${formatPct(stock.changePct)}</span>
            </div>
          </td>
          <td class="col-spark">
            ${renderSparklineSVG(stock.history, stock.changePct >= 0)}
          </td>
          <td class="num mono ${revClass}">${stock.revYoY >= 0 ? '+' : ''}${stock.revYoY.toFixed(1)}%</td>
          <td class="num mono">${stock.trustBuyDays > 0 ? `<span class="text-gold">連 ${stock.trustBuyDays} 日</span>` : '—'}</td>
          <td class="num mono">${stock.volRatio.toFixed(2)}x</td>
          <td class="col-pillars">
            <div class="pillar-bars">
              <div class="pbar-row">
                <span>基</span>
                <div class="pbar-track"><div class="pbar-fill pbar-f" style="width:${fundamental}%"></div></div>
                <span class="mono">${fundamental}</span>
              </div>
              <div class="pbar-row">
                <span>籌</span>
                <div class="pbar-track"><div class="pbar-fill pbar-c" style="width:${chips}%"></div></div>
                <span class="mono">${chips}</span>
              </div>
              <div class="pbar-row">
                <span>技</span>
                <div class="pbar-track"><div class="pbar-fill pbar-t" style="width:${technical}%"></div></div>
                <span class="mono">${technical}</span>
              </div>
            </div>
          </td>
          <td class="num">
            <div class="score-cell">
              <span class="score-num mono">${evalResult.totalScore}</span>
              <span class="grade-badge grade-${evalResult.grade}">${evalResult.grade}</span>
            </div>
          </td>
        </tr>
      `;
    })
    .join('');
}

// ==================== Stock Detail Drawer ====================
function updateDrawerStarBtn(code) {
  const btn = document.getElementById('drawer-star-btn');
  if (!btn) return;
  const watched = isWatched(code);
  btn.textContent = watched ? '★' : '☆';
  btn.classList.toggle('text-gold', watched);
}

function openStockDrawer(code) {
  const stock = state.stocks.find((s) => s.code === code);
  if (!stock) return;
  state.drawerCode = code;

  const evalResult = evaluateStock(stock, state.weights);
  const isUp = stock.changePct >= 0;

  document.getElementById('drawer-sector').textContent = stock.sector;
  document.getElementById('drawer-title').textContent = `${stock.code} ${stock.name}`;
  updateDrawerStarBtn(code);

  const ep = evalResult.entryPlan;
  let entryPlanCardHtml = '';
  if (ep) {
    const pillCls =
      ep.status === 'in_zone' || ep.status === 'breakout'
        ? 'ep-pill-good'
        : ep.status === 'overheated'
          ? 'ep-pill-hot'
          : ep.status === 'avoid'
            ? 'ep-pill-avoid'
            : 'ep-pill-wait';
    const trustLine = ep.trustCost10d
      ? `<span class="ep-trust-chip">🏦 投信近10日加權成本：<strong class="mono">${formatPrice(ep.trustCost10d)}</strong> 元</span>`
      : '';
    const trailLine = ep.trailingStopPrice
      ? `<span class="ep-trail-chip">🛡️ 獲利移動停利線：<strong class="mono">${formatPrice(ep.trailingStopPrice)}</strong> 元</span>`
      : '';
    const rsChip = Number.isFinite(Number(stock.rsRating))
      ? `<span class="ep-rs-chip">📈 RS 評級：<strong class="mono">${stock.rsRating}</strong>/99</span>`
      : '';
    entryPlanCardHtml = `
      <div class="entry-plan-card">
        <div class="entry-plan-head">
          <span class="entry-plan-title">🎯 V6 精準進場點位與風控作戰卡</span>
          <span class="entry-status-pill ${pillCls}">${escapeHTML(ep.statusLabel)}</span>
        </div>
        <div class="entry-plan-grid">
          <div class="entry-plan-cell">
            <span class="muted-label">建議進場區間</span>
            <strong class="mono text-up">${formatPrice(ep.entryLow)} ～ ${formatPrice(ep.entryHigh)}</strong>
          </div>
          <div class="entry-plan-cell">
            <span class="muted-label">最高不追價上限</span>
            <strong class="mono text-gold">${formatPrice(ep.maxChasePrice)}</strong>
          </div>
          <div class="entry-plan-cell">
            <span class="muted-label">結構防守停損價</span>
            <strong class="mono text-down">${formatPrice(ep.stopLossPrice)}</strong>
          </div>
          <div class="entry-plan-cell">
            <span class="muted-label">波段目標 (買區風報比)</span>
            <strong class="mono">${formatPrice(ep.targetPrice)} <small>(${ep.rrAtZone.toFixed(1)}:1)</small></strong>
          </div>
        </div>
        <div class="entry-plan-meta">
          <span>📐 錨定依據：${escapeHTML(ep.basis)}</span>
          ${trustLine}
          ${trailLine}
          ${rsChip}
        </div>
        <p class="entry-plan-note">${escapeHTML(ep.actionNote)}</p>
      </div>
    `;
  }

  const body = document.getElementById('drawer-body');
  body.innerHTML = `
    <div class="drawer-price-row">
      <div>
        <span class="muted-label">最新參考價</span>
        <strong class="drawer-price-big mono ${isUp ? 'text-up' : 'text-down'}">${formatPrice(stock.price)}</strong>
        <span class="pct-pill ${isUp ? 'pct-up' : 'pct-down'}" style="margin-left:8px;">${formatPct(stock.changePct)}</span>
      </div>
      <div style="text-align:right;">
        <span class="muted-label">必勝總分</span>
        <div class="score-cell">
          <span class="score-num mono" style="font-size:1.5rem;">${evalResult.totalScore}</span>
          <span class="grade-badge grade-${evalResult.grade}">${evalResult.grade} 級</span>
        </div>
      </div>
    </div>

    <p class="result-verdict" style="margin:0;">${escapeHTML(evalResult.verdict)}</p>

    ${entryPlanCardHtml}

    <div class="chart-card">
      <div class="chart-legend">
        <span>20 日價格走勢</span>
        <span>實線：收盤價 ・ 虛線：5MA 均線</span>
      </div>
      ${renderDetailPriceChartSVG(stock.history, isUp)}
    </div>

    <div class="radar-container">
      ${renderRadarSVG(evalResult.radarAxes)}
    </div>

    <div>
      <h4 class="sub-heading">官方真實量化因子檢核</h4>
      <ul class="factor-list">
        ${evalResult.factors
          .map(
            (f) => `
          <li class="factor-item">
            <span class="factor-left">
              <span class="factor-dot dot-${f.status}"></span>
              <span>${escapeHTML(f.label)}</span>
            </span>
            <span class="factor-right">${escapeHTML(f.valueText)} (${f.points}/${f.maxPoints})</span>
          </li>
        `
          )
          .join('')}
      </ul>
    </div>

    <div class="form-actions">
      <button type="button" class="btn-primary" id="drawer-btn-analyze">載入診斷室微調</button>
      <button type="button" class="btn-secondary" id="drawer-btn-calc">帶入建議買點算張數 →</button>
    </div>
  `;

  document.getElementById('drawer-btn-analyze').addEventListener('click', () => {
    loadStockIntoAnalyzer(stock);
    closeStockDrawer();
    switchView('analyzer');
  });

  document.getElementById('drawer-btn-calc').addEventListener('click', () => {
    loadStockPlanIntoCalculator(stock);
    closeStockDrawer();
    switchView('calculator');
  });

  document.getElementById('drawer-backdrop').classList.remove('hidden');
  document.getElementById('stock-drawer').classList.remove('hidden');
}

function closeStockDrawer() {
  state.drawerCode = null;
  document.getElementById('drawer-backdrop').classList.add('hidden');
  document.getElementById('stock-drawer').classList.add('hidden');
}

// ==================== Analyzer View ====================
function loadStockIntoAnalyzer(stock) {
  document.getElementById('an-code').value = stock.code;
  document.getElementById('an-name').value = stock.name;
  document.getElementById('an-price').value = stock.price;
  document.getElementById('an-rev-yoy').value = stock.revYoY ?? '';
  document.getElementById('an-eps-yoy').value = stock.epsYoY ?? '';
  document.getElementById('an-gm-delta').value = stock.gmDelta ?? '';
  document.getElementById('an-pe').value = stock.pe ?? '';
  document.getElementById('an-trust-days').value = stock.trustBuyDays ?? 0;
  document.getElementById('an-inst-net').value = stock.instNet5d ?? 0;
  document.getElementById('an-big-holder').value = stock.bigHolderDelta ?? '';
  document.getElementById('an-margin-ratio').value = stock.marginRatio ?? 0;
  document.getElementById('an-ma-align').value = stock.maAlign;
  document.getElementById('an-vol-ratio').value = stock.volRatio;
  document.getElementById('an-bias20').value = stock.bias20;
  document.getElementById('an-momentum').value = stock.momentum;
  runAnalyzer();
}

function parseOptionalFloat(id) {
  const raw = document.getElementById(id).value.trim();
  if (raw === '') return null;
  const n = parseFloat(raw);
  return Number.isFinite(n) ? n : null;
}

function getAnalyzerStockFromForm() {
  return {
    code: document.getElementById('an-code').value.trim() || '0000',
    name: document.getElementById('an-name').value.trim() || '自訂標的',
    sector: '診斷室自訂',
    price: parseFloat(document.getElementById('an-price').value) || 100,
    changePct: 2.0,
    revYoY: parseFloat(document.getElementById('an-rev-yoy').value) || 0,
    epsYoY: parseOptionalFloat('an-eps-yoy'),
    gmDelta: parseOptionalFloat('an-gm-delta'),
    pe: parseFloat(document.getElementById('an-pe').value) || 0,
    trustBuyDays: parseInt(document.getElementById('an-trust-days').value, 10) || 0,
    instNet5d: parseInt(document.getElementById('an-inst-net').value, 10) || 0,
    bigHolderDelta: parseOptionalFloat('an-big-holder'),
    marginRatio: parseFloat(document.getElementById('an-margin-ratio').value) || 0,
    maAlign: document.getElementById('an-ma-align').value,
    volRatio: parseFloat(document.getElementById('an-vol-ratio').value) || 1,
    bias20: parseFloat(document.getElementById('an-bias20').value) || 0,
    momentum: document.getElementById('an-momentum').value
  };
}

function runAnalyzer() {
  const stock = getAnalyzerStockFromForm();
  const res = evaluateStock(stock, state.weights);

  document.getElementById('analyzer-gauge').innerHTML = renderGaugeSVG(res.totalScore, res.grade);
  document.getElementById('res-stock-title').textContent = `${stock.code} ${stock.name}`;

  const badge = document.getElementById('res-grade-badge');
  badge.textContent = `${res.grade} 級`;
  badge.className = `grade-badge grade-${res.grade}`;

  document.getElementById('res-verdict').textContent = res.verdict;
  document.getElementById('res-f-score').textContent = `${res.pillarScores.fundamental}`;
  document.getElementById('res-c-score').textContent = `${res.pillarScores.chips}`;
  document.getElementById('res-t-score').textContent = `${res.pillarScores.technical}`;

  document.getElementById('analyzer-radar').innerHTML = renderRadarSVG(res.radarAxes);
  document.getElementById('analyzer-factors').innerHTML = res.factors
    .map(
      (f) => `
      <li class="factor-item">
        <span class="factor-left">
          <span class="factor-dot dot-${f.status}"></span>
          <span>${escapeHTML(f.label)}</span>
        </span>
        <span class="factor-right">${escapeHTML(f.valueText)} (${f.points}/${f.maxPoints})</span>
      </li>
    `
    )
    .join('');
}

// ==================== Risk Calculator View ====================
function loadPriceIntoCalculator(price) {
  const p = roundTwTick(Number(price) || 100);
  document.getElementById('calc-entry').value = p;
  document.getElementById('calc-stop').value = roundTwTick(p * 0.92, 'down');
  document.getElementById('calc-target').value = roundTwTick(p * 1.24, 'up');
  runCalculator();
}

function loadStockPlanIntoCalculator(stock) {
  if (!stock) return;
  const ep = evaluateStock(stock, state.weights).entryPlan;
  if (!ep) {
    loadPriceIntoCalculator(stock.price);
    return;
  }

  let recEntry =
    ep.status === 'in_zone' || ep.status === 'breakout'
      ? roundTwTick(stock.price)
      : ep.entryHigh;
  if (recEntry <= ep.stopLossPrice) {
    recEntry = ep.entryLow;
  }
  const stopPrice =
    ep.stopLossPrice < recEntry ? ep.stopLossPrice : roundTwTick(recEntry * 0.94, 'down');
  const targetPrice =
    ep.targetPrice > recEntry ? ep.targetPrice : roundTwTick(recEntry * 1.15, 'up');

  document.getElementById('calc-entry').value = recEntry;
  document.getElementById('calc-stop').value = stopPrice;
  document.getElementById('calc-target').value = targetPrice;
  runCalculator();
  showToast(
    `已帶入 ${stock.code} ${stock.name}：建議進場 ${formatPrice(recEntry)} 元／結構停損 ${formatPrice(stopPrice)} 元／目標 ${formatPrice(targetPrice)} 元`
  );
}

function runCalculator() {
  const params = {
    capital: parseFloat(document.getElementById('calc-capital').value) || 0,
    riskPct: parseFloat(document.getElementById('calc-risk-pct').value) || 0,
    entryPrice: parseFloat(document.getElementById('calc-entry').value) || 0,
    stopPrice: parseFloat(document.getElementById('calc-stop').value) || 0,
    targetPrice: parseFloat(document.getElementById('calc-target').value) || 0,
    feeDiscount: parseFloat(document.getElementById('calc-discount').value) || 0.28,
    taxRate: parseFloat(document.getElementById('calc-tax-type').value) || 0.003
  };

  const out = calculateRiskPosition(params);
  const warnEl = document.getElementById('calc-warning');

  if (!out.valid) {
    warnEl.textContent = out.warning;
    warnEl.classList.remove('hidden');
    return;
  }

  if (out.warning) {
    warnEl.textContent = out.warning;
    warnEl.classList.remove('hidden');
  } else {
    warnEl.classList.add('hidden');
  }

  document.getElementById('out-lots').textContent = `${out.recommendedLots} 張`;
  document.getElementById('out-shares').textContent = `精算上限 ${out.recommendedShares.toLocaleString('zh-TW')} 股`;
  document.getElementById('out-rr').textContent = `${Math.max(0, out.rrRatio).toFixed(2)} : 1`;
  document.getElementById('out-rr-label').textContent = out.rrLabel;

  const absLoss = Math.abs(out.lossPct);
  const absGain = Math.max(0, out.gainPct);
  const barSum = absLoss + absGain || 1;
  document.getElementById('rr-bar-loss').style.width = `${(absLoss / barSum) * 100}%`;
  document.getElementById('rr-bar-gain').style.width = `${(absGain / barSum) * 100}%`;
  document.getElementById('out-loss-pct').textContent = `停損 ${out.lossPct.toFixed(1)}%`;
  document.getElementById('out-gain-pct').textContent = `停利 ${out.gainPct >= 0 ? '+' : ''}${out.gainPct.toFixed(1)}%`;

  document.getElementById('out-total-cost').textContent = formatMoney(out.totalCost);
  document.getElementById('out-capital-usage').textContent = `${out.capitalUsagePct.toFixed(1)}%`;
  document.getElementById('out-breakeven').textContent = out.breakEvenPrice.toFixed(2);
  document.getElementById('out-max-loss').textContent = `-${formatMoney(out.maxLoss)}`;
  document.getElementById('out-target-profit').textContent = `${out.targetProfit >= 0 ? '+' : ''}${formatMoney(out.targetProfit)}`;
  document.getElementById('out-fees').textContent = formatMoney(out.roundTripFees);
}

function initChecklist() {
  const saved = loadJSON(STORAGE_KEYS.checklist, {});
  const inputs = document.querySelectorAll('#entry-checklist input[type="checkbox"]');
  const updateStatus = () => {
    const checked = Array.from(inputs).filter((i) => i.checked).length;
    const statusEl = document.getElementById('checklist-status');
    statusEl.textContent =
      checked === inputs.length
        ? `已完成 ${checked} / ${inputs.length} 項紀律檢核 — 符合高紀律進場標準！`
        : `已完成 ${checked} / ${inputs.length} 項紀律檢核`;
    statusEl.classList.toggle('text-up', checked === inputs.length);
  };

  inputs.forEach((input) => {
    input.checked = Boolean(saved[input.dataset.check]);
    input.addEventListener('change', () => {
      saved[input.dataset.check] = input.checked;
      saveJSON(STORAGE_KEYS.checklist, saved);
      updateStatus();
    });
  });
  updateStatus();
}

// ==================== Watchlist & Portfolio Ledger View ====================
function renderWatchlist() {
  const grid = document.getElementById('watchlist-grid');
  const emptyEl = document.getElementById('watchlist-empty');
  if (!grid) return;

  const items = state.watchlist
    .map((code) => state.stocks.find((s) => s.code === code))
    .filter(Boolean);

  let totalCost = 0;
  let totalValue = 0;
  let alertCount = 0;

  if (items.length === 0) {
    grid.innerHTML = '';
    emptyEl.classList.remove('hidden');
  } else {
    emptyEl.classList.add('hidden');
    grid.innerHTML = items
      .map((stock) => {
        const ev = evaluateStock(stock, state.weights);
        const isUp = stock.changePct >= 0;
        const note = state.notes[stock.code] || '';
        const pos = state.positions[stock.code] || { buyPrice: '', lots: '' };
        const buyPrice = parseFloat(pos.buyPrice) || 0;
        const lots = parseFloat(pos.lots) || 0;
        const ma20 = stock.ma20 || Number((stock.price / (1 + (stock.bias20 || 0) / 100)).toFixed(1));

        let alertHTML = '';
        let pnlLine = '';
        if (buyPrice > 0 && lots > 0) {
          const shares = lots * 1000;
          const cost = buyPrice * shares;
          const val = stock.price * shares;
          const pnl = val - cost;
          const pnlPct = ((stock.price - buyPrice) / buyPrice) * 100;
          totalCost += cost;
          totalValue += val;

          pnlLine = `<span class="mono ${pnl >= 0 ? 'text-up' : 'text-down'}" style="font-size:0.78rem;font-weight:700;">未實現：${pnl >= 0 ? '+' : ''}${formatMoney(pnl)} (${pnlPct >= 0 ? '+' : ''}${pnlPct.toFixed(1)}%)</span>`;

          if (pnlPct <= -7.5) {
            alertCount += 1;
            alertHTML = `<div class="pos-alert pos-alert-stop">🛑 觸及 V5 防守停損線 (-7.5%)，請嚴守紀律</div>`;
          } else if (stock.price < ma20 && pnlPct > 0) {
            alertCount += 1;
            alertHTML = `<div class="pos-alert pos-alert-warn">⚠️ 收盤跌破月線 (${ma20})，觸發 V5 移動停利防線</div>`;
          } else if (pnlPct >= 9.0) {
            alertCount += 1;
            alertHTML = `<div class="pos-alert pos-alert-profit">🎯 獲利達 +${pnlPct.toFixed(1)}%！達 V5 分批鎖利點，建議出半保本、餘下守月線 (${ma20})</div>`;
          } else {
            alertHTML = `<div class="pos-alert pos-alert-warn" style="opacity:0.85;">📌 續抱觀察中｜月線防守參考：${ma20} 元</div>`;
          }
        }

        return `
          <article class="watch-card" data-watch-code="${escapeHTML(stock.code)}">
            <div class="watch-card-top">
              <div>
                <div class="stock-name-row">
                  <span class="stock-code">${escapeHTML(stock.code)}</span>
                  <span class="stock-name">${escapeHTML(stock.name)}</span>
                  <span class="grade-badge grade-${ev.grade}">${ev.grade}</span>
                </div>
                <span class="stock-sector">${escapeHTML(stock.sector)}</span>
              </div>
              <div class="price-cell">
                <span class="price-main mono ${isUp ? 'text-up' : 'text-down'}">${formatPrice(stock.price)}</span>
                <span class="pct-pill ${isUp ? 'pct-up' : 'pct-down'}">${formatPct(stock.changePct)}</span>
              </div>
            </div>

            <div class="pos-row">
              <div class="pos-field">
                <label>買進均價 (NT$)</label>
                <input type="number" step="0.5" min="0" data-pos-price="${escapeHTML(stock.code)}" value="${pos.buyPrice !== '' ? escapeHTML(pos.buyPrice) : ''}" placeholder="未持股可留空" />
              </div>
              <div class="pos-field">
                <label>持有張數 (張)</label>
                <input type="number" step="0.1" min="0" data-pos-lots="${escapeHTML(stock.code)}" value="${pos.lots !== '' ? escapeHTML(pos.lots) : ''}" placeholder="如 1" />
              </div>
            </div>

            ${pnlLine}
            ${alertHTML}

            <div class="watch-metrics">
              <div>
                <span class="muted-label">必勝總分</span>
                <strong class="mono">${ev.totalScore}</strong>
              </div>
              <div>
                <span class="muted-label">營收 YoY</span>
                <strong class="mono ${stock.revYoY >= 0 ? 'text-up' : 'text-down'}">${stock.revYoY >= 0 ? '+' : ''}${stock.revYoY.toFixed(1)}%</strong>
              </div>
              <div>
                <span class="muted-label">月線 (20MA)</span>
                <strong class="mono text-gold">${ma20}</strong>
              </div>
            </div>

            <input
              type="text"
              class="watch-note"
              data-note-code="${escapeHTML(stock.code)}"
              value="${escapeHTML(note)}"
              placeholder="輸入操作筆記、關鍵支撐或停損價位..."
            />

            <div class="watch-actions">
              <button type="button" class="btn-secondary btn-sm" data-watch-detail="${escapeHTML(stock.code)}">戰力明細</button>
              <button type="button" class="btn-secondary btn-sm" data-watch-calc="${escapeHTML(stock.code)}">算部位</button>
              <button type="button" class="btn-secondary btn-sm" data-watch-remove="${escapeHTML(stock.code)}">移除</button>
            </div>
          </article>
        `;
      })
      .join('');
  }

  // 更新持股帳本總覽條
  const totalPnl = totalValue - totalCost;
  const setTxt = (id, txt) => {
    const el = document.getElementById(id);
    if (el) el.textContent = txt;
  };
  setTxt('pf-total-cost', formatMoney(totalCost));
  setTxt('pf-total-value', formatMoney(totalValue));
  const pnlEl = document.getElementById('pf-total-pnl');
  if (pnlEl) {
    pnlEl.textContent = `${totalPnl >= 0 ? '+' : ''}${formatMoney(totalPnl)}`;
    pnlEl.className = `summary-value mono ${totalPnl > 0 ? 'text-up' : totalPnl < 0 ? 'text-down' : ''}`;
  }
  setTxt('pf-alert-count', `${alertCount} 檔`);
}

// ==================== Modals ====================
function openModal(id) {
  document.getElementById('modal-backdrop').classList.remove('hidden');
  document.getElementById(id).classList.remove('hidden');
}

function closeModals() {
  document.getElementById('modal-backdrop').classList.add('hidden');
  document.querySelectorAll('.modal').forEach((m) => m.classList.add('hidden'));
}

// ==================== PWA Lifecycle ====================
function initPWA() {
  // Service Worker registration
  if ('serviceWorker' in navigator) {
    window.addEventListener('load', async () => {
      try {
        const reg = await navigator.serviceWorker.register('./sw.js');
        reg.addEventListener('updatefound', () => {
          const newWorker = reg.installing;
          if (!newWorker) return;
          newWorker.addEventListener('statechange', () => {
            if (newWorker.state === 'installed' && navigator.serviceWorker.controller) {
              const banner = document.getElementById('status-banner');
              banner.innerHTML = `<span>偵測到新版本，立即重新整理以套用最新功能</span><button id="btn-sw-reload">更新</button>`;
              banner.classList.remove('hidden');
              document.getElementById('btn-sw-reload').addEventListener('click', () => {
                newWorker.postMessage({ type: 'SKIP_WAITING' });
                window.location.reload();
              });
            }
          });
        });
      } catch {
        // SW registration skipped on non-HTTPS/file protocols
      }
    });
  }

  // Install prompt capture
  window.addEventListener('beforeinstallprompt', (e) => {
    e.preventDefault();
    state.deferredInstallPrompt = e;
  });

  window.addEventListener('appinstalled', () => {
    state.deferredInstallPrompt = null;
    showToast('已成功安裝「台股飆股必勝方程式」App！');
  });

  // Online / Offline indicator
  const updateOnlineStatus = () => {
    const banner = document.getElementById('status-banner');
    if (!navigator.onLine) {
      banner.textContent = '目前處於離線模式 — 系統將使用本機快取資料繼續運作';
      banner.classList.remove('hidden');
    } else if (banner.textContent.includes('離線模式')) {
      banner.classList.add('hidden');
    }
  };
  window.addEventListener('online', updateOnlineStatus);
  window.addEventListener('offline', updateOnlineStatus);
  updateOnlineStatus();
}

// ==================== Event Bindings ====================
function bindEvents() {
  // Navigation
  document.querySelectorAll('[data-view]').forEach((btn) => {
    btn.addEventListener('click', () => switchView(btn.dataset.view));
  });
  document.getElementById('brand-home').addEventListener('click', (e) => {
    e.preventDefault();
    switchView('screener');
  });

  // Theme toggle
  document.getElementById('btn-theme-toggle').addEventListener('click', () => {
    const current = document.documentElement.getAttribute('data-theme');
    applyTheme(current === 'dark' ? 'light' : 'dark');
  });

  // Install PWA button
  document.getElementById('btn-install-pwa').addEventListener('click', async () => {
    if (state.deferredInstallPrompt) {
      state.deferredInstallPrompt.prompt();
      const { outcome } = await state.deferredInstallPrompt.userChoice;
      if (outcome === 'accepted') {
        state.deferredInstallPrompt = null;
      }
    } else {
      openModal('install-modal');
    }
  });

  // Sync TWSE live prices
  document.getElementById('btn-sync-twse').addEventListener('click', async () => {
    const btn = document.getElementById('btn-sync-twse');
    btn.classList.add('spinning');
    btn.disabled = true;

    const result = await fetchTwseLivePrices(state.stocks);
    btn.classList.remove('spinning');
    btn.disabled = false;

    if (result.ok && result.updatedCount > 0) {
      state.stocks = result.stocks;
      saveJSON(STORAGE_KEYS.stocks, state.stocks);
      document.getElementById('data-source-label').textContent = `證交所盤後同步成功（${result.syncedAt} 更新 ${result.updatedCount} 檔）`;
      renderScreener();
      if (state.view === 'watchlist') renderWatchlist();
      showToast(`已同步 ${result.updatedCount} 檔證交所最新報價`);
    } else {
      showToast(result.reason || '無法同步證交所報價，維持本機資料');
    }
  });

  // Strategy preset chips
  document.querySelectorAll('[data-preset]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const key = btn.dataset.preset;
      if (!STRATEGY_PRESETS[key]) return;
      state.preset = key;
      state.weights = { ...STRATEGY_PRESETS[key].weights };
      saveJSON(STORAGE_KEYS.weights, state.weights);
      syncWeightSlidersUI();
      renderScreener();
      if (state.view === 'analyzer') runAnalyzer();
    });
  });

  // Weight sliders
  ['fundamental', 'chips', 'technical'].forEach((axis) => {
    const el = document.getElementById(`weight-${axis}`);
    el.addEventListener('input', () => {
      state.preset = 'custom';
      state.weights[axis] = parseInt(el.value, 10) || 10;
      saveJSON(STORAGE_KEYS.weights, state.weights);
      syncWeightSlidersUI();
      renderScreener();
    });
  });

  // Screener filters
  document.getElementById('search-input').addEventListener('input', (e) => {
    state.filters.search = e.target.value;
    renderScreener();
  });
  document.getElementById('filter-sector').addEventListener('change', (e) => {
    state.filters.sector = e.target.value;
    renderScreener();
  });
  document.getElementById('filter-grade').addEventListener('change', (e) => {
    state.filters.grade = e.target.value;
    renderScreener();
  });
  document.getElementById('sort-by').addEventListener('change', (e) => {
    state.filters.sortBy = e.target.value;
    renderScreener();
  });
  document.getElementById('btn-reset-filters').addEventListener('click', () => {
    state.filters = { search: '', sector: 'all', grade: 'all', sortBy: 'score' };
    document.getElementById('search-input').value = '';
    document.getElementById('filter-sector').value = 'all';
    document.getElementById('filter-grade').value = 'all';
    document.getElementById('sort-by').value = 'score';
    renderScreener();
  });

  // Table row click & star click delegation
  document.getElementById('screener-tbody').addEventListener('click', (e) => {
    const starBtn = e.target.closest('[data-star]');
    if (starBtn) {
      e.stopPropagation();
      toggleWatchlist(starBtn.dataset.star);
      return;
    }
    const row = e.target.closest('tr[data-code]');
    if (row) {
      openStockDrawer(row.dataset.code);
    }
  });

  // Drawer events
  document.getElementById('drawer-close-btn').addEventListener('click', closeStockDrawer);
  document.getElementById('drawer-backdrop').addEventListener('click', closeStockDrawer);
  document.getElementById('drawer-star-btn').addEventListener('click', () => {
    if (state.drawerCode) toggleWatchlist(state.drawerCode);
  });

  // Analyzer events
  document.getElementById('analyzer-form').addEventListener('input', runAnalyzer);
  document.getElementById('analyzer-preset-select').addEventListener('change', (e) => {
    const stock = state.stocks.find((s) => s.code === e.target.value);
    if (stock) loadStockIntoAnalyzer(stock);
  });
  document.getElementById('btn-save-analyzed').addEventListener('click', () => {
    const item = getAnalyzerStockFromForm();
    const existingIdx = state.stocks.findIndex((s) => s.code === item.code);
    if (existingIdx >= 0) {
      state.stocks[existingIdx] = { ...state.stocks[existingIdx], ...item };
    } else {
      item.history = [item.price * 0.94, item.price * 0.96, item.price * 0.98, item.price];
      state.stocks.unshift(item);
    }
    if (!state.watchlist.includes(item.code)) {
      state.watchlist.unshift(item.code);
    }
    saveJSON(STORAGE_KEYS.stocks, state.stocks);
    saveJSON(STORAGE_KEYS.watchlist, state.watchlist);
    populateSectorFilter();
    populateAnalyzerPresetSelect();
    updateWatchlistBadges();
    renderScreener();
    showToast(`已儲存 ${item.code} ${item.name} 並加入自選追蹤`);
  });
  document.getElementById('btn-send-to-calc').addEventListener('click', () => {
    const item = getAnalyzerStockFromForm();
    const matched = state.stocks.find((s) => s.code === item.code);
    loadStockPlanIntoCalculator(matched ? { ...matched, ...item } : item);
    switchView('calculator');
  });

  // Calculator events
  ['calc-capital', 'calc-risk-pct', 'calc-entry', 'calc-stop', 'calc-target', 'calc-discount', 'calc-tax-type'].forEach((id) => {
    document.getElementById(id).addEventListener('input', runCalculator);
    document.getElementById(id).addEventListener('change', runCalculator);
  });
  document.querySelectorAll('[data-stop-pct]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const entry = parseFloat(document.getElementById('calc-entry').value) || 0;
      const pct = parseFloat(btn.dataset.stopPct) || 7;
      if (entry > 0) {
        document.getElementById('calc-stop').value = roundTwTick(entry * (1 - pct / 100), 'down');
        runCalculator();
      }
    });
  });

  // Watchlist delegation
  document.getElementById('watchlist-grid').addEventListener('click', (e) => {
    const detailBtn = e.target.closest('[data-watch-detail]');
    if (detailBtn) return openStockDrawer(detailBtn.dataset.watchDetail);

    const calcBtn = e.target.closest('[data-watch-calc]');
    if (calcBtn) {
      const st = state.stocks.find((s) => s.code === calcBtn.dataset.watchCalc);
      if (st) {
        loadStockPlanIntoCalculator(st);
        switchView('calculator');
      }
      return;
    }

    const remBtn = e.target.closest('[data-watch-remove]');
    if (remBtn) toggleWatchlist(remBtn.dataset.watchRemove);
  });

  document.getElementById('watchlist-grid').addEventListener('input', (e) => {
    const noteInput = e.target.closest('[data-note-code]');
    if (noteInput) {
      state.notes[noteInput.dataset.noteCode] = noteInput.value;
      saveJSON(STORAGE_KEYS.notes, state.notes);
      return;
    }
    const priceInput = e.target.closest('[data-pos-price]');
    const lotsInput = e.target.closest('[data-pos-lots]');
    if (priceInput || lotsInput) {
      const code = priceInput ? priceInput.dataset.posPrice : lotsInput.dataset.posLots;
      if (!state.positions[code]) state.positions[code] = { buyPrice: '', lots: '' };
      if (priceInput) state.positions[code].buyPrice = priceInput.value;
      if (lotsInput) state.positions[code].lots = lotsInput.value;
      saveJSON(STORAGE_KEYS.positions, state.positions);
    }
  });

  document.getElementById('watchlist-grid').addEventListener('change', (e) => {
    if (e.target.closest('[data-pos-price]') || e.target.closest('[data-pos-lots]')) {
      renderWatchlist();
    }
  });

  document.getElementById('btn-go-screener').addEventListener('click', () => switchView('screener'));

  // Export / Import Watchlist JSON
  document.getElementById('btn-export-json').addEventListener('click', () => {
    const payload = {
      exportedAt: new Date().toISOString(),
      watchlist: state.watchlist,
      notes: state.notes,
      positions: state.positions,
      weights: state.weights
    };
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `tw-superstock-backup-${new Date().toISOString().slice(0, 10)}.json`;
    a.click();
    URL.revokeObjectURL(url);
    showToast('已匯出自選股與持股帳本備份檔 (JSON)');
  });

  document.getElementById('input-import-json').addEventListener('change', async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const data = JSON.parse(await file.text());
      if (Array.isArray(data.watchlist)) {
        state.watchlist = data.watchlist;
        saveJSON(STORAGE_KEYS.watchlist, state.watchlist);
      }
      if (data.notes && typeof data.notes === 'object') {
        state.notes = data.notes;
        saveJSON(STORAGE_KEYS.notes, state.notes);
      }
      if (data.positions && typeof data.positions === 'object') {
        state.positions = data.positions;
        saveJSON(STORAGE_KEYS.positions, state.positions);
      }
      if (data.weights && typeof data.weights === 'object') {
        state.weights = data.weights;
        saveJSON(STORAGE_KEYS.weights, state.weights);
        syncWeightSlidersUI();
      }
      updateWatchlistBadges();
      renderScreener();
      renderWatchlist();
      showToast('已成功還原自選股與策略權重設定');
    } catch {
      showToast('JSON 檔案格式不正確，無法匯入');
    }
    e.target.value = '';
  });

  // Add Custom Stock Modal
  document.getElementById('btn-open-add-stock').addEventListener('click', () => openModal('add-stock-modal'));
  document.getElementById('modal-close-btn').addEventListener('click', closeModals);
  document.getElementById('modal-cancel-btn').addEventListener('click', closeModals);
  document.getElementById('modal-backdrop').addEventListener('click', closeModals);
  document.getElementById('install-modal-close').addEventListener('click', closeModals);
  document.getElementById('install-modal-ok').addEventListener('click', closeModals);

  document.getElementById('add-stock-form').addEventListener('submit', (e) => {
    e.preventDefault();
    const code = document.getElementById('new-code').value.trim();
    const name = document.getElementById('new-name').value.trim();
    const sector = document.getElementById('new-sector').value.trim() || '自訂關注';
    const price = parseFloat(document.getElementById('new-price').value) || 100;
    const changePct = parseFloat(document.getElementById('new-change').value) || 0;
    const revYoY = parseFloat(document.getElementById('new-rev').value) || 0;
    const trustBuyDays = parseInt(document.getElementById('new-trust').value, 10) || 0;
    const volRatio = parseFloat(document.getElementById('new-vol').value) || 1;

    const newStock = {
      code,
      name,
      sector,
      price,
      changePct,
      revYoY,
      epsYoY: revYoY * 1.1,
      gmDelta: revYoY > 15 ? 1.2 : 0.2,
      pe: 22.0,
      trustBuyDays,
      instNet5d: trustBuyDays * 800,
      bigHolderDelta: trustBuyDays >= 3 ? 0.85 : 0.1,
      marginRatio: 14.0,
      maAlign: changePct >= 2 ? 'bullish_all' : 'bullish_short',
      volRatio,
      bias20: Math.max(1, changePct * 1.8),
      momentum: changePct >= 2 ? 'golden_strong' : 'bullish_hold',
      history: [price * 0.93, price * 0.95, price * 0.97, price * 0.99, price]
    };

    const idx = state.stocks.findIndex((s) => s.code === code);
    if (idx >= 0) state.stocks[idx] = newStock;
    else state.stocks.unshift(newStock);

    saveJSON(STORAGE_KEYS.stocks, state.stocks);
    populateSectorFilter();
    populateAnalyzerPresetSelect();
    renderScreener();
    closeModals();
    e.target.reset();
    showToast(`已新增 ${code} ${name} 至選股雷達`);
  });

  // V5 Sniper-only filter button
  const sniperBtn = document.getElementById('btn-sniper-only');
  if (sniperBtn) {
    sniperBtn.addEventListener('click', () => {
      state.filters.sniperOnly = !state.filters.sniperOnly;
      sniperBtn.classList.toggle('active', state.filters.sniperOnly);
      sniperBtn.setAttribute('aria-pressed', String(state.filters.sniperOnly));
      renderScreener();
    });
  }

  // Golden Pullback filter button
  const pullbackBtn = document.getElementById('btn-pullback-only');
  if (pullbackBtn) {
    pullbackBtn.addEventListener('click', () => {
      state.filters.pullbackOnly = !state.filters.pullbackOnly;
      pullbackBtn.classList.toggle('active', state.filters.pullbackOnly);
      pullbackBtn.setAttribute('aria-pressed', String(state.filters.pullbackOnly));
      renderScreener();
    });
  }

  // Backtest Lab sandbox controls
  const btInputs = [
    'bt-min-score', 'bt-max-bias', 'bt-stop', 'bt-partial', 'bt-hold',
    'bt-use-market', 'bt-use-rs', 'bt-use-antichase', 'bt-use-ma20exit'
  ];
  btInputs.forEach((id) => {
    const el = document.getElementById(id);
    if (!el) return;
    el.addEventListener('input', () => renderBacktestLab(true));
    el.addEventListener('change', () => renderBacktestLab(true));
  });

  const rerunSeedBtn = document.getElementById('btn-rerun-seed');
  if (rerunSeedBtn) {
    rerunSeedBtn.addEventListener('click', () => {
      state.backtestSeed += 1;
      state.backtestDataset = null;
      renderBacktestLab();
      showToast(`已切換至市場情境種子 #${state.backtestSeed} 重新回測`);
    });
  }

  const horizonSelect = document.getElementById('bt-horizon');
  if (horizonSelect) {
    horizonSelect.addEventListener('change', () => {
      state.backtestDays = parseInt(horizonSelect.value, 10) || 2500;
      state.backtestDataset = null;
      renderBacktestLab();
      const yrs = Math.round(state.backtestDays / 250);
      showToast(`已切換回測期間為 ${yrs} 年（${state.backtestDays.toLocaleString()} 交易日）`);
    });
  }

  const csvInput = document.getElementById('input-csv-backtest');
  if (csvInput) {
    csvInput.addEventListener('change', async (e) => {
      const file = e.target.files?.[0];
      if (!file) return;
      const text = await file.text();
      const cfg = getCustomBacktestConfig();
      const res = runRealCsvBacktest(text, cfg);
      const box = document.getElementById('csv-result-box');
      const title = document.getElementById('csv-result-title');
      const body = document.getElementById('csv-result-body');

      if (!res.ok) {
        showToast(res.reason);
      } else {
        title.textContent = `真實歷史 CSV 回測結果：${file.name}（${res.dateRange}，共 ${res.barCount} 交易日）`;
        body.innerHTML = `
          <div class="summary-strip" style="margin-bottom:10px;">
            <div class="summary-cell"><span class="summary-label">交易次數</span><strong class="summary-value mono">${res.totalTrades}</strong></div>
            <div class="summary-cell"><span class="summary-label">勝率</span><strong class="summary-value mono text-up">${res.winRate}%</strong></div>
            <div class="summary-cell"><span class="summary-label">獲利因子 (PF)</span><strong class="summary-value mono text-gold">${res.profitFactor}</strong></div>
            <div class="summary-cell"><span class="summary-label">累計報酬 / MDD</span><strong class="summary-value mono">${res.totalReturnPct >= 0 ? '+' : ''}${res.totalReturnPct}% / -${res.maxDrawdown}%</strong></div>
          </div>
        `;
        box.classList.remove('hidden');
        showToast(`已完成 ${file.name} 真實日 K 回測（共 ${res.totalTrades} 筆交易）`);
      }
      e.target.value = '';
    });
  }

  const closeCsvBtn = document.getElementById('btn-close-csv');
  if (closeCsvBtn) {
    closeCsvBtn.addEventListener('click', () => {
      document.getElementById('csv-result-box').classList.add('hidden');
    });
  }

  // Escape key closes modals & drawer
  window.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      closeStockDrawer();
      closeModals();
    }
  });
}

// ==================== Backtest Lab View ====================
function getCustomBacktestConfig() {
  return {
    id: 'custom',
    name: '自訂沙盒策略',
    desc: '使用者自訂參數',
    minScore: parseInt(document.getElementById('bt-min-score')?.value, 10) || 80,
    maxBias20: parseFloat(document.getElementById('bt-max-bias')?.value) || 11,
    stopLossPct: parseFloat(document.getElementById('bt-stop')?.value) || 8,
    partialTriggerPct: parseFloat(document.getElementById('bt-partial')?.value) || 0,
    trailingDropPct: 10,
    maxHoldDays: parseInt(document.getElementById('bt-hold')?.value, 10) || 30,
    useMarketFilter: Boolean(document.getElementById('bt-use-market')?.checked),
    useRS: Boolean(document.getElementById('bt-use-rs')?.checked),
    useAntiChaseFilter: Boolean(document.getElementById('bt-use-antichase')?.checked),
    ma20Exit: Boolean(document.getElementById('bt-use-ma20exit')?.checked),
    minFundamental: 60,
    minChips: 65,
    minTechnical: 60,
    minTrustDays: 3,
    maxPositions: 5
  };
}

function renderBacktestLab(customOnly = false) {
  const days = state.backtestDays || parseInt(document.getElementById('bt-horizon')?.value, 10) || 2500;
  state.backtestDays = days;
  const endDay = days - 2;
  const oosStart = Math.floor(days * 0.7);
  const years = Math.round(days / 250);

  if (!state.backtestDataset || state.backtestDataset.days !== days) {
    state.backtestDataset = generateTaiwanMarketDataset(days, state.backtestSeed);
  }
  const ds = state.backtestDataset;
  const seedLabel = document.getElementById('bt-seed-label');
  if (seedLabel) {
    seedLabel.textContent = `${years} 年（${days.toLocaleString()} 交易日 × 18 檔）・種子 #${state.backtestSeed}`;
  }

  const vResults = STRATEGY_VERSIONS.map((v) => ({
    full: runStrategyBacktest(ds, v, 60, endDay),
    oos: runStrategyBacktest(ds, v, oosStart, endDay)
  }));

  if (!customOnly) {
    const tbody = document.getElementById('ablation-tbody');
    if (tbody) {
      tbody.innerHTML = vResults
        .map(({ full, oos }, idx) => {
          const isBest = idx === vResults.length - 1;
          return `
            <tr class="${isBest ? 'row-highlight' : ''}">
              <td>
                <strong>${escapeHTML(full.name)}</strong>
                <span class="bt-version-desc">${escapeHTML(full.desc)}</span>
              </td>
              <td class="num mono">${full.totalTrades}</td>
              <td class="num mono ${full.winRate >= 70 ? 'text-up' : ''}"><strong>${full.winRate.toFixed(1)}%</strong></td>
              <td class="num mono ${oos.winRate >= 65 ? 'text-up' : ''}">${oos.winRate.toFixed(1)}% <span class="bt-version-desc">(${oos.totalTrades}筆)</span></td>
              <td class="num mono text-gold"><strong>${full.profitFactor.toFixed(2)}</strong></td>
              <td class="num mono ${full.cagr >= 0 ? 'text-up' : 'text-down'}">${full.cagr >= 0 ? '+' : ''}${full.cagr.toFixed(1)}%/年</td>
              <td class="num mono text-down">-${full.maxDrawdown.toFixed(1)}%</td>
            </tr>
          `;
        })
        .join('');
    }
  }

  // Custom sandbox run
  const customCfg = getCustomBacktestConfig();
  const customRes = runStrategyBacktest(ds, customCfg, 60, endDay);

  document.getElementById('bt-custom-wr').textContent = `${customRes.winRate.toFixed(1)}%`;
  document.getElementById('bt-custom-pf').textContent = customRes.profitFactor.toFixed(2);
  document.getElementById('bt-custom-ret').textContent = `${customRes.cagr >= 0 ? '+' : ''}${customRes.cagr.toFixed(1)}%/年`;
  document.getElementById('bt-custom-mdd').textContent = `-${customRes.maxDrawdown.toFixed(1)}%`;

  // Render equity curve comparison (V1 vs V5 vs Custom)
  const v1 = vResults[0].full;
  const v5 = vResults[vResults.length - 1].full;
  document.getElementById('bt-equity-chart').innerHTML = renderEquityCurveSVG(
    [
      { label: 'V1 基準版', data: v1.dailyEquity, color: 'var(--ink-muted)', strokeWidth: 1.6, dashed: true },
      { label: 'V5 終極狙擊版', data: v5.dailyEquity, color: 'var(--up)', strokeWidth: 2.3 },
      { label: '自訂沙盒', data: customRes.dailyEquity, color: 'var(--gold)', strokeWidth: 1.9 }
    ],
    oosStart
  );

  // Recent 12 trades table
  const tradesTbody = document.getElementById('bt-trades-tbody');
  if (tradesTbody) {
    const recent = customRes.trades.slice(-12).reverse();
    tradesTbody.innerHTML = recent.length
      ? recent
          .map(
            (t) => `
          <tr>
            <td><strong>${escapeHTML(t.code)}</strong> ${escapeHTML(t.name)}</td>
            <td class="num mono">D${t.entryDay} → D${t.exitDay} (${t.holdDays}日)</td>
            <td class="num mono ${t.win ? 'text-up' : 'text-down'}">${t.netRetPct >= 0 ? '+' : ''}${t.netRetPct.toFixed(1)}%</td>
            <td>${escapeHTML(t.exitReason)}</td>
          </tr>
        `
          )
          .join('')
      : `<tr><td colspan="4" style="text-align:center;color:var(--ink-muted);">目前條件過嚴，查無交易紀錄</td></tr>`;
  }
}

// ==================== Daily Auto-Updated V5 Picks Loader ====================
async function loadDailyPicks(forceBust = false) {
  const regimeText = document.getElementById('market-regime-text');
  const regimeDot = document.getElementById('market-regime-dot');
  const updatedEl = document.getElementById('daily-updated-at');
  const chipsWrap = document.getElementById('daily-top-chips');

  try {
    const bust = forceBust ? Date.now() : Math.floor(Date.now() / 60000);
    const res = await fetch(`./data/daily_picks.json?t=${bust}`, forceBust ? { cache: 'no-store' } : undefined);
    if (!res.ok) throw new Error('HTTP ' + res.status);
    const data = await res.json();

    // 1. 更新大盤多頭濾網燈號
    if (data.market && regimeText && regimeDot) {
      regimeText.textContent = data.market.statusText || '大盤多頭濾網已就緒';
      regimeDot.classList.toggle('bear', data.market.bullish === false);
    }
    if (data.updatedAt && updatedEl) {
      state.dailyUpdatedAt = data.updatedAt;
      updatedEl.textContent = `最新同步：${data.updatedAt}`;
      const srcLabel = document.getElementById('data-source-label');
      if (srcLabel) srcLabel.textContent = `自動排程（${data.updatedAt}）`;
    }

    if (Array.isArray(data.sectorRotation)) {
      state.sectorRotation = data.sectorRotation;
    }
    if (Array.isArray(data.dynamicDarkHorses)) {
      state.dynamicDarkHorses = data.dynamicDarkHorses;
    }
    if (data.podcastTrends && typeof data.podcastTrends === 'object') {
      state.podcastTrends = data.podcastTrends;
    }
    renderRotationView();

    // 2. 合併自動抓取的最新個股報價與籌碼（保留使用者自訂的新增標的）
    if (Array.isArray(data.stocks) && data.stocks.length > 0) {
      const mergedMap = new Map(state.stocks.map((s) => [s.code, s]));
      for (const fresh of data.stocks) {
        if (fresh && fresh.code) {
          mergedMap.set(fresh.code, fresh);
        }
      }
      state.stocks = Array.from(mergedMap.values());
      saveJSON(STORAGE_KEYS.stocks, state.stocks);
      populateSectorFilter();
      populateAnalyzerPresetSelect();
      renderScreener();
      if (state.view === 'watchlist') renderWatchlist();
    }

    // 3. 渲染今日 V5 精選推薦點擊標籤
    if (chipsWrap) {
      const picks = Array.isArray(data.v5TopPicks) && data.v5TopPicks.length > 0
        ? data.v5TopPicks
        : state.stocks
            .map((s) => ({ ...s, ...evaluateStock(s, state.weights) }))
            .sort((a, b) => b.totalScore - a.totalScore)
            .slice(0, 5)
            .map((x) => ({ code: x.code, name: x.name, score: x.totalScore }));

      chipsWrap.innerHTML = picks
        .map((p) => {
          const matched = state.stocks.find((s) => s.code === p.code);
          const liveScore = matched ? evaluateStock(matched, state.weights).totalScore : p.score;
          return `
          <button type="button" class="pick-chip" data-pick-code="${escapeHTML(p.code)}">
            <span>${escapeHTML(p.code)} ${escapeHTML(p.name)}</span>
            <span class="pick-score">${liveScore}分</span>
          </button>
        `;
        })
        .join('');

      chipsWrap.querySelectorAll('[data-pick-code]').forEach((btn) => {
        btn.addEventListener('click', () => openStockDrawer(btn.dataset.pickCode));
      });
    }
  } catch {
    if (regimeText) regimeText.textContent = '離線模式：顯示本機快取標的與 V5 評分';
  }
}

// ==================== Capital Rotation Radar View ====================
function renderRotationView() {
  const sectors = state.sectorRotation || [];
  const darkHorses = state.dynamicDarkHorses || [];

  const updatedEl = document.getElementById('rotation-updated-at');
  if (updatedEl && state.dailyUpdatedAt) {
    updatedEl.textContent = `盤後掃描：${state.dailyUpdatedAt}`;
  }

  const countBy = (q) => sectors.filter((s) => s.quadrant === q).length;
  const setTxt = (id, val) => {
    const el = document.getElementById(id);
    if (el) el.textContent = String(val);
  };
  setTxt('rot-leading-count', countBy('leading'));
  setTxt('rot-improving-count', countBy('improving'));
  setTxt('rot-weakening-count', countBy('weakening'));
  setTxt('rot-lagging-count', countBy('lagging'));

  const chartWrap = document.getElementById('rotation-rrg-chart');
  if (chartWrap) {
    chartWrap.innerHTML = sectors.length
      ? renderRotationQuadrantSVG(sectors)
      : '<p class="empty-state">尚未載入族群資金輪動資料。</p>';
  }

  const dhGrid = document.getElementById('dark-horse-grid');
  if (dhGrid) {
    dhGrid.innerHTML = darkHorses.length
      ? darkHorses
          .map((dh) => {
            const matched = state.stocks.find((s) => s.code === dh.code);
            const liveScore = matched ? evaluateStock(matched, state.weights).totalScore : dh.score;
            return `
          <article class="dark-horse-card" data-dh-code="${escapeHTML(dh.code)}">
            <div class="watch-card-top">
              <div>
                <div class="stock-name-row">
                  <span class="stock-code">${escapeHTML(dh.code)}</span>
                  <span class="stock-name">${escapeHTML(dh.name)}</span>
                  <span class="sniper-tag">${liveScore}分</span>
                </div>
                <span class="stock-sector">${escapeHTML(dh.sector)}</span>
              </div>
              <div class="price-cell">
                <span class="price-main mono ${dh.changePct >= 0 ? 'text-up' : 'text-down'}">${formatPrice(dh.price)}</span>
                <span class="pct-pill ${dh.changePct >= 0 ? 'pct-up' : 'pct-down'}">${formatPct(dh.changePct)}</span>
              </div>
            </div>
            <p class="dh-reason">${escapeHTML(dh.reason)}</p>
          </article>
        `;
          })
          .join('')
      : '<p class="meta-item">今日盤後未偵測到符合門檻的新增黑馬股，請持續關注核心 V5 標的。</p>';

    dhGrid.querySelectorAll('[data-dh-code]').forEach((card) => {
      card.addEventListener('click', () => openStockDrawer(card.dataset.dhCode));
    });
  }

  const tbody = document.getElementById('rotation-tbody');
  if (tbody) {
    tbody.innerHTML = sectors
      .map((s) => {
        const chgClass = s.avgChangePct >= 0 ? 'text-up' : 'text-down';
        const instClass = s.instNet5dLots >= 0 ? 'text-up' : 'text-down';
        return `
          <tr>
            <td><strong>${escapeHTML(s.name)}</strong></td>
            <td><span class="quad-badge quad-${escapeHTML(s.quadrant)}">${escapeHTML(s.quadrantLabel)}</span></td>
            <td class="num mono">${s.tradeValueBillion} 億 <span class="bt-version-desc">佔比 ${s.volumeSharePct}%</span></td>
            <td class="num mono ${chgClass}">${s.avgChangePct >= 0 ? '+' : ''}${s.avgChangePct.toFixed(2)}%</td>
            <td class="num mono ${instClass}">${s.instNet5dLots >= 0 ? '+' : ''}${s.instNet5dLots.toLocaleString('zh-TW')} 張</td>
            <td class="num mono text-gold">${s.trustActiveCount} 檔</td>
            <td class="num">
              <button type="button" class="pick-chip" data-rot-leader="${escapeHTML(s.leaderCode)}">
                <span>${escapeHTML(s.leaderCode)} ${escapeHTML(s.leaderName)}</span>
                <span class="${s.leaderChangePct >= 0 ? 'text-up' : 'text-down'} mono">${s.leaderChangePct >= 0 ? '+' : ''}${s.leaderChangePct}%</span>
              </button>
            </td>
          </tr>
        `;
      })
      .join('');

    tbody.querySelectorAll('[data-rot-leader]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const code = btn.dataset.rotLeader;
        if (state.stocks.some((st) => st.code === code)) {
          openStockDrawer(code);
        } else {
          showToast(`${code} 為族群領頭羊，可至「個股診斷」輸入數值深入檢核`);
        }
      });
    });
  }

  // 渲染財經 Podcast AI 內化趨勢與籌碼驗證標的
  const podModeEl = document.getElementById('podcast-ai-mode-badge');
  const podTopicsWrap = document.getElementById('podcast-topics-row');
  const podPicksGrid = document.getElementById('podcast-picks-grid');
  const podGrid = document.getElementById('podcast-episodes-grid');
  const pod = state.podcastTrends || { hotTopics: [], synthesizedPicks: [], episodes: [] };

  if (podModeEl) {
    podModeEl.textContent = pod.aiEnabled
      ? '🎙️ Gemini 音檔內化已啟用｜自動除業配 × 籌碼交叉驗證'
      : '📝 除業配文字解析模式（於 GitHub Secrets 設定 GEMINI_API_KEY 即可聽音檔內化）';
  }

  if (podTopicsWrap) {
    podTopicsWrap.innerHTML = (pod.hotTopics || []).length
      ? pod.hotTopics
          .map((t) => {
            const stanceCls =
              t.stance === 'bullish'
                ? 'quad-leading'
                : t.stance === 'caution'
                  ? 'quad-lagging'
                  : 'quad-improving';
            const stanceTag = t.stanceLabel ? `・${escapeHTML(t.stanceLabel)}` : '';
            const titleAttr = t.rationale ? ` title="${escapeHTML(t.rationale)}"` : '';
            return `<span class="quad-badge ${stanceCls}"${titleAttr}>🎙️ ${escapeHTML(t.topic)}${stanceTag} (${Number(t.mentions) || 0})</span>`;
          })
          .join('')
      : '<span class="meta-item">等待排程同步最新 Podcast 內化趨勢關鍵字</span>';
  }

  if (podPicksGrid) {
    const synthPicks = pod.synthesizedPicks || [];
    podPicksGrid.innerHTML = synthPicks.length
      ? synthPicks
          .map((p) => {
            const matched = state.stocks.find((s) => s.code === p.code);
            const liveScore = matched ? evaluateStock(matched, state.weights).totalScore : p.score;
            const verdictCls =
              p.verdictType === 'pullback' || p.verdictType === 'confirmed'
                ? 'quad-leading'
                : p.verdictType === 'caution' || p.verdictType === 'overheated'
                  ? 'quad-lagging'
                  : 'quad-improving';
            return `
          <article class="dark-horse-card podcast-pick-card" data-pod-pick="${escapeHTML(p.code)}">
            <div class="watch-card-top">
              <div>
                <div class="stock-name-row">
                  <span class="stock-code">${escapeHTML(p.code)}</span>
                  <span class="stock-name">${escapeHTML(p.name)}</span>
                  <span class="sniper-tag">${Number(liveScore) || 0}分</span>
                </div>
                <span class="stock-sector">🎙️ ${escapeHTML(p.theme || p.sector)}</span>
              </div>
              <div class="price-cell">
                <span class="price-main mono ${Number(p.changePct) >= 0 ? 'text-up' : 'text-down'}">${formatPrice(p.price)}</span>
                <span class="pct-pill ${Number(p.changePct) >= 0 ? 'pct-up' : 'pct-down'}">${formatPct(p.changePct)}</span>
              </div>
            </div>
            <div class="podcast-pick-verdict">
              <span class="quad-badge ${verdictCls}">${escapeHTML(p.verdict || '')}</span>
            </div>
            <p class="dh-reason">${escapeHTML(p.reason || '')}</p>
          </article>
        `;
          })
          .join('')
      : '<p class="meta-item">排程完成內化後，將在此自動列出「Podcast 趨勢 × 台股籌碼驗證」具體標的。</p>';

    podPicksGrid.querySelectorAll('[data-pod-pick]').forEach((card) => {
      card.addEventListener('click', () => {
        const code = card.dataset.podPick;
        if (state.stocks.some((st) => st.code === code)) {
          openStockDrawer(code);
        } else {
          showToast(`${code} 為 Podcast 趨勢驗證標的，可至「個股診斷」輸入數值深入檢核`);
        }
      });
    });
  }

  if (podGrid) {
    podGrid.innerHTML = (pod.episodes || []).length
      ? pod.episodes
          .map((ep) => {
            const safeLink = sanitizeExternalUrl(ep.link);
            const aiTag = ep.aiAnalyzed ? '<span class="podcast-ai-tag">AI 音檔內化</span>' : '';
            const pointsHtml =
              Array.isArray(ep.keyPoints) && ep.keyPoints.length > 0
                ? `<ul class="podcast-points">${ep.keyPoints
                    .slice(0, 3)
                    .map((pt) => `<li>${escapeHTML(pt)}</li>`)
                    .join('')}</ul>`
                : `<p class="podcast-summary">${escapeHTML(ep.summary || '')}</p>`;
            const warnHtml =
              Array.isArray(ep.riskWarnings) && ep.riskWarnings.length > 0
                ? `<p class="podcast-warn">⚠️ ${escapeHTML(ep.riskWarnings[0])}</p>`
                : '';
            return `
          <article class="podcast-card">
            <div class="podcast-meta">
              <span>${escapeHTML(ep.podcast)} ${aiTag}</span>
              <span class="mono" style="color:var(--ink-muted);font-weight:400;">${escapeHTML(ep.pubDate || '')}</span>
            </div>
            <h4 class="podcast-title">${
              safeLink
                ? `<a href="${escapeHTML(safeLink)}" target="_blank" rel="noopener noreferrer" style="color:inherit;text-decoration:none;">${escapeHTML(ep.title)} ↗</a>`
                : escapeHTML(ep.title)
            }</h4>
            ${pointsHtml}
            ${warnHtml}
          </article>
        `;
          })
          .join('')
      : '<p class="meta-item">尚無 Podcast 節目資料。</p>';
  }
}

// ==================== Live Signal Track Record & Home Performance Board ====================
async function loadSignalHistory(forceBust = false) {
  try {
    const bust = forceBust ? Date.now() : Math.floor(Date.now() / 60000);
    const res = await fetch(`./data/signal_history.json?t=${bust}`, forceBust ? { cache: 'no-store' } : undefined);
    if (!res.ok) return;
    state.signalHistory = await res.json();
    renderLiveTrackRecord();
    renderHomePerfBoard();
  } catch {
    // Offline fallback
  }
}

function renderHomePerfBoard() {
  const sumEl = document.getElementById('home-perf-summary');
  const tbody = document.getElementById('home-perf-tbody');
  const hist = state.signalHistory;
  if (!tbody) return;

  if (!hist || !Array.isArray(hist.signals) || hist.signals.length === 0) {
    if (sumEl) sumEl.textContent = '尚無歷史推薦追蹤紀錄';
    tbody.innerHTML = `<tr><td colspan="7" style="text-align:center;color:var(--ink-muted);">排程執行後將自動追蹤歷次 V5 推薦標的績效</td></tr>`;
    return;
  }

  const sm = hist.summary || {};
  const avgVal = Number(sm.avgReturnPct ?? 0);
  if (sumEl) {
    sumEl.textContent = `追蹤 ${sm.totalTracked || hist.signals.length} 筆｜勝率 ${sm.winRatePct ?? 0}%｜平均 ${avgVal >= 0 ? '+' : ''}${avgVal.toFixed(1)}%`;
  }

  tbody.innerHTML = hist.signals
    .slice(0, 10)
    .map((s) => {
      const ret = Number(s.returnPct || 0);
      const retCls = ret > 0 ? 'text-up' : ret < 0 ? 'text-down' : '';
      const todayChg = s.todayChangePct;
      const todayHtml =
        todayChg !== undefined && todayChg !== null
          ? `<span class="${Number(todayChg) > 0 ? 'text-up' : Number(todayChg) < 0 ? 'text-down' : ''}">${Number(todayChg) > 0 ? '+' : ''}${Number(todayChg).toFixed(2)}%</span>`
          : '<span style="color:var(--ink-muted);">—</span>';
      const statusCls = s.status.includes('鎖利') ? 'quad-leading' : s.status.includes('停損') ? 'quad-lagging' : 'quad-improving';
      return `
        <tr class="home-perf-row" data-perf-code="${escapeHTML(s.code)}">
          <td class="mono">${escapeHTML(s.signalDate)}</td>
          <td><strong>${escapeHTML(s.code)}</strong> ${escapeHTML(s.name)} <span class="bt-version-desc">${escapeHTML(s.sector || '')}</span></td>
          <td class="num mono">${formatPrice(s.entryPrice)} → <strong>${formatPrice(s.currentPrice)}</strong></td>
          <td class="num mono">${todayHtml}</td>
          <td class="num mono ${retCls}"><strong>${ret > 0 ? '+' : ''}${ret.toFixed(2)}%</strong></td>
          <td class="num mono text-up">+${Number(s.maxReturnPct || 0).toFixed(1)}%</td>
          <td><span class="quad-badge ${statusCls}">${escapeHTML(s.status)}</span></td>
        </tr>
      `;
    })
    .join('');

  tbody.querySelectorAll('[data-perf-code]').forEach((row) => {
    row.addEventListener('click', () => {
      const code = row.dataset.perfCode;
      if (state.stocks.some((st) => st.code === code)) {
        openStockDrawer(code);
      } else {
        showToast(`${code} 為歷史推薦標的（已不在目前核心名單）`);
      }
    });
  });
}

function renderLiveTrackRecord() {
  const sumEl = document.getElementById('live-track-summary');
  const tbody = document.getElementById('live-track-tbody');
  const hist = state.signalHistory;
  if (!tbody) return;

  if (!hist || !Array.isArray(hist.signals) || hist.signals.length === 0) {
    if (sumEl) sumEl.textContent = '尚無歷史推薦追蹤紀錄';
    tbody.innerHTML = `<tr><td colspan="6" style="text-align:center;color:var(--ink-muted);">每日 16:30 排程執行後將自動累積實戰戰績</td></tr>`;
    return;
  }

  const sm = hist.summary || {};
  if (sumEl) {
    sumEl.textContent = `累計追蹤 ${sm.totalTracked || hist.signals.length} 筆｜實戰勝率 ${sm.winRatePct ?? 0}%｜平均報酬 ${(sm.avgReturnPct || 0) >= 0 ? '+' : ''}${sm.avgReturnPct ?? 0}%`;
  }

  tbody.innerHTML = hist.signals
    .slice(0, 15)
    .map((s) => {
      const retCls = s.returnPct >= 0 ? 'text-up' : 'text-down';
      const statusCls = s.status.includes('鎖利') ? 'quad-leading' : s.status.includes('停損') ? 'quad-lagging' : 'quad-improving';
      return `
        <tr>
          <td class="mono">${escapeHTML(s.signalDate)}</td>
          <td><strong>${escapeHTML(s.code)}</strong> ${escapeHTML(s.name)} <span class="bt-version-desc">${escapeHTML(s.sector || '')}</span></td>
          <td class="num mono">${formatPrice(s.entryPrice)} → ${formatPrice(s.currentPrice)}</td>
          <td class="num mono ${retCls}"><strong>${s.returnPct >= 0 ? '+' : ''}${Number(s.returnPct).toFixed(1)}%</strong></td>
          <td class="num mono text-up">+${Number(s.maxReturnPct || 0).toFixed(1)}%</td>
          <td><span class="quad-badge ${statusCls}">${escapeHTML(s.status)}</span></td>
        </tr>
      `;
    })
    .join('');
}

// ==================== Intraday Live Refresh (Plan B: Direct Proxy + Snapshot Sync) ====================
function parseMisNumber(raw) {
  const n = Number(String(raw ?? '').replace(/,/g, '').trim());
  return Number.isFinite(n) && n > 0 ? n : 0;
}

async function fetchMisQuotesViaProxy(proxyBase, exChList) {
  const quotes = {};
  const base = proxyBase.replace(/\/+$/, '');
  const batchSize = 25;
  for (let i = 0; i < exChList.length; i += batchSize) {
    const chunk = exChList.slice(i, i + batchSize);
    const url = `${base}?ex_ch=${encodeURIComponent(chunk.join('|'))}`;
    const res = await fetch(url, { cache: 'no-store' });
    if (!res.ok) throw new Error(`Proxy HTTP ${res.status}`);
    const payload = await res.json();
    for (const item of payload.msgArray || []) {
      const code = String(item.c || '').trim();
      if (!code) continue;
      let price = parseMisNumber(item.z);
      if (!price && item.b) price = parseMisNumber(String(item.b).split('_')[0]);
      if (!price && item.a) price = parseMisNumber(String(item.a).split('_')[0]);
      const yClose = parseMisNumber(item.y);
      if (!price) price = yClose;
      if (!price) continue;
      const changePct = yClose > 0 ? Number((((price - yClose) / yClose) * 100).toFixed(2)) : 0;
      quotes[code] = { price, prevClose: yClose, changePct, time: String(item.t || '') };
    }
  }
  return quotes;
}

const DEFAULT_PROXY_URL = 'https://twse-proxy.acerica2002.workers.dev';

function getActiveProxyUrl() {
  const saved = localStorage.getItem(STORAGE_KEYS.proxyUrl);
  if (saved === null) return DEFAULT_PROXY_URL;
  return saved.trim();
}

async function refreshIntradayQuotes() {
  const btn = document.getElementById('btn-live-refresh');
  if (btn) {
    btn.classList.add('is-loading');
    btn.textContent = '⏳ 刷新中...';
  }
  try {
    // 1. 先向 GitHub Pages 拉取最新無快取盤中／盤後快照
    await Promise.all([loadDailyPicks(true), loadSignalHistory(true)]);

    // 2. 若有設定 Cloudflare Worker 即時代理，嘗試直接抓取 TWSE MIS 5秒即時報價
    const proxyUrl = getActiveProxyUrl();
    if (proxyUrl) {
      let quotes = null;
      try {
        const codeMarket = new Map();
        state.stocks.forEach((s) => codeMarket.set(s.code, s.market === 'TWO' ? 'otc' : 'tse'));
        if (state.signalHistory && Array.isArray(state.signalHistory.signals)) {
          state.signalHistory.signals.forEach((sig) => {
            if (!codeMarket.has(sig.code)) codeMarket.set(sig.code, 'tse');
          });
        }
        const exChList = ['tse_t00.tw', ...Array.from(codeMarket.entries()).map(([c, m]) => `${m}_${c}.tw`)];
        quotes = await fetchMisQuotesViaProxy(proxyUrl, exChList);
      } catch {
        showToast('✓ 已同步 GitHub 最新盤中快照（目前網路防火牆阻擋即時代理，手機 4G/5G 可秒連）');
        return;
      }
      const count = Object.keys(quotes).length;

      if (count > 0) {
        if (quotes.t00) {
          const q = quotes.t00;
          const regimeText = document.getElementById('market-regime-text');
          if (regimeText) {
            const sign = q.changePct >= 0 ? '+' : '';
            regimeText.textContent = `⚡ 即時加權指數 ${q.price.toLocaleString('zh-TW')} (${sign}${q.changePct.toFixed(2)}%)｜盤中直連更新 ${q.time || ''}`;
          }
        }
        state.stocks.forEach((s) => {
          const q = quotes[s.code];
          if (!q) return;
          s.price = q.price;
          s.changePct = q.changePct;
          if (Array.isArray(s.history) && s.history.length >= 2) {
            s.history[s.history.length - 1] = q.price;
          }
        });
        saveJSON(STORAGE_KEYS.stocks, state.stocks);

        if (state.signalHistory && Array.isArray(state.signalHistory.signals)) {
          const sigs = state.signalHistory.signals;
          sigs.forEach((sig) => {
            const q = quotes[sig.code];
            if (!q || !sig.entryPrice) return;
            sig.currentPrice = q.price;
            sig.todayChangePct = q.changePct;
            sig.returnPct = Number((((q.price - sig.entryPrice) / sig.entryPrice) * 100).toFixed(2));
            sig.maxReturnPct = Number(Math.max(Number(sig.maxReturnPct || sig.returnPct), sig.returnPct).toFixed(2));
            if (sig.maxReturnPct >= 9.0) sig.status = '已達分批鎖利 (+9%)';
            else if (sig.returnPct <= -7.5) sig.status = '觸及停損防線';
            else sig.status = '追蹤中';
          });
          const evaled = sigs.filter((s) => (s.daysElapsed || 0) >= 1 || s.returnPct !== 0);
          const wins = evaled.filter((s) => s.returnPct > 0 || (s.maxReturnPct || 0) >= 9.0);
          state.signalHistory.summary = {
            totalTracked: sigs.length,
            evaluatedCount: evaled.length,
            winRatePct: evaled.length ? Number(((wins.length / evaled.length) * 100).toFixed(1)) : 0,
            avgReturnPct: evaled.length
              ? Number((evaled.reduce((a, b) => a + Number(b.returnPct || 0), 0) / evaled.length).toFixed(2))
              : 0
          };
        }

        const nowTime = new Date().toLocaleTimeString('zh-TW', { hour12: false });
        const updatedEl = document.getElementById('daily-updated-at');
        if (updatedEl) updatedEl.textContent = `⚡ 即時直連：${nowTime}`;

        renderScreener();
        renderHomePerfBoard();
        renderLiveTrackRecord();
        if (state.view === 'watchlist') renderWatchlist();
        showToast(`⚡ 已透過即時代理更新 ${count} 檔 TWSE MIS 盤中報價與推薦績效`);
        return;
      }
    }

    showToast('✓ 已同步最新盤中／盤後快照與推薦標的績效');
  } catch (err) {
    showToast(`即時刷新失敗：${err.message || '請確認網路或代理網址'}`);
  } finally {
    if (btn) {
      btn.classList.remove('is-loading');
      btn.textContent = '🔄 即時刷新';
    }
  }
}

function configureProxyUrl() {
  const current = getActiveProxyUrl();
  const input = window.prompt(
    '請確認或修改您的 Cloudflare Worker 即時報價代理網址。\n留空按確定可停用即時代理，改用 GitHub 盤中排程快照：',
    current
  );
  if (input === null) return;
  const trimmed = input.trim();
  if (!trimmed) {
    localStorage.setItem(STORAGE_KEYS.proxyUrl, '');
    showToast('已停用即時代理，將使用 GitHub 盤中快照');
    return;
  }
  if (!/^https:\/\//i.test(trimmed)) {
    showToast('網址格式錯誤，請以 https:// 開頭');
    return;
  }
  localStorage.setItem(STORAGE_KEYS.proxyUrl, trimmed);
  showToast('✓ 已儲存即時代理網址！現在點「🔄 即時刷新」即可秒抓盤中報價');
  refreshIntradayQuotes();
}

function bindIntradayControls() {
  const refreshBtn = document.getElementById('btn-live-refresh');
  if (refreshBtn) refreshBtn.addEventListener('click', refreshIntradayQuotes);

  const proxyBtn = document.getElementById('btn-proxy-config');
  if (proxyBtn) proxyBtn.addEventListener('click', configureProxyUrl);

  const toggleBtn = document.getElementById('btn-toggle-perf-panel');
  const perfBody = document.getElementById('home-perf-body');
  if (toggleBtn && perfBody) {
    toggleBtn.addEventListener('click', () => {
      const hidden = perfBody.classList.toggle('hidden');
      toggleBtn.textContent = hidden ? '展開' : '收合';
      toggleBtn.setAttribute('aria-expanded', String(!hidden));
    });
  }
}

// ==================== Bootstrap ====================
function init() {
  initTheme();
  populateSectorFilter();
  populateAnalyzerPresetSelect();
  syncWeightSlidersUI();
  updateWatchlistBadges();
  renderScreener();
  runAnalyzer();
  runCalculator();
  initChecklist();
  bindEvents();
  bindIntradayControls();
  initPWA();
  loadDailyPicks();
  loadSignalHistory();

  const initialHash = window.location.hash.replace('#', '');
  if (initialHash) {
    switchView(initialHash);
  }
}

init();
