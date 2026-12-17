/**
 * 台股飆股必勝方程式 — 範例資料庫與證交所 OpenAPI 報價同步模組
 * 內建 18 檔台股主流族群代表標的，支援 100% 離線運作；
 * 連線時可嘗試透過臺灣證券交易所 OpenAPI 同步最新盤後收盤價與漲跌。
 */

function buildSeries(endPrice, trendPct, volatility = 0.018, seed = 1) {
  const days = 20;
  const startPrice = endPrice / (1 + trendPct / 100);
  const series = [];
  let s = seed * 9301 + 49297;
  const nextRand = () => {
    s = (s * 9301 + 49297) % 233280;
    return s / 233280;
  };

  for (let i = 0; i < days; i++) {
    const progress = i / (days - 1);
    const curve = startPrice + (endPrice - startPrice) * Math.pow(progress, 1.15);
    const wave = i === days - 1 ? 0 : (nextRand() - 0.48) * 2 * volatility * curve;
    series.push(Number((curve + wave).toFixed(1)));
  }
  series[days - 1] = endPrice;
  return series;
}

export const INITIAL_STOCKS = [
  {
    code: '3017',
    name: '奇鋐',
    sector: 'AI 散熱模組',
    price: 685,
    changePct: 4.58,
    revYoY: 42.5,
    epsYoY: 58.0,
    gmDelta: 1.8,
    pe: 24.5,
    trustBuyDays: 7,
    instNet5d: 6420,
    bigHolderDelta: 1.45,
    marginRatio: 14.2,
    maAlign: 'bullish_all',
    volRatio: 2.15,
    bias20: 6.8,
    momentum: 'golden_strong',
    history: buildSeries(685, 14.5, 0.02, 11)
  },
  {
    code: '2059',
    name: '川湖',
    sector: 'AI 伺服器導軌',
    price: 1485,
    changePct: 3.85,
    revYoY: 64.2,
    epsYoY: 82.4,
    gmDelta: 3.1,
    pe: 22.8,
    trustBuyDays: 9,
    instNet5d: 1890,
    bigHolderDelta: 1.92,
    marginRatio: 8.6,
    maAlign: 'bullish_all',
    volRatio: 1.95,
    bias20: 7.4,
    momentum: 'golden_strong',
    history: buildSeries(1485, 18.2, 0.017, 17)
  },
  {
    code: '2330',
    name: '台積電',
    sector: '晶圓代工',
    price: 1085,
    changePct: 1.88,
    revYoY: 34.8,
    epsYoY: 46.2,
    gmDelta: 2.4,
    pe: 21.5,
    trustBuyDays: 6,
    instNet5d: 28400,
    bigHolderDelta: 0.72,
    marginRatio: 4.1,
    maAlign: 'bullish_all',
    volRatio: 1.48,
    bias20: 4.9,
    momentum: 'bullish_hold',
    history: buildSeries(1085, 9.6, 0.012, 23)
  },
  {
    code: '3131',
    name: '弘塑',
    sector: '先進封裝設備',
    price: 1620,
    changePct: 5.19,
    revYoY: 48.6,
    epsYoY: 61.5,
    gmDelta: 1.5,
    pe: 31.2,
    trustBuyDays: 5,
    instNet5d: 1120,
    bigHolderDelta: 1.68,
    marginRatio: 18.5,
    maAlign: 'bullish_all',
    volRatio: 2.38,
    bias20: 8.9,
    momentum: 'golden_strong',
    history: buildSeries(1620, 16.4, 0.024, 31)
  },
  {
    code: '2345',
    name: '智邦',
    sector: '高速網通 / AI 交換器',
    price: 724,
    changePct: 3.13,
    revYoY: 51.4,
    epsYoY: 38.7,
    gmDelta: 0.9,
    pe: 26.4,
    trustBuyDays: 8,
    instNet5d: 5180,
    bigHolderDelta: 1.15,
    marginRatio: 9.8,
    maAlign: 'bullish_all',
    volRatio: 1.82,
    bias20: 6.1,
    momentum: 'golden_strong',
    history: buildSeries(724, 13.8, 0.018, 37)
  },
  {
    code: '3653',
    name: '健策',
    sector: 'AI 散熱模組',
    price: 1390,
    changePct: 2.96,
    revYoY: 39.2,
    epsYoY: 52.0,
    gmDelta: 2.2,
    pe: 34.0,
    trustBuyDays: 6,
    instNet5d: 1460,
    bigHolderDelta: 1.05,
    marginRatio: 11.4,
    maAlign: 'bullish_all',
    volRatio: 1.65,
    bias20: 5.5,
    momentum: 'bullish_hold',
    history: buildSeries(1390, 11.5, 0.019, 41)
  },
  {
    code: '2382',
    name: '廣達',
    sector: 'AI 伺服器',
    price: 308,
    changePct: 2.33,
    revYoY: 46.8,
    epsYoY: 44.1,
    gmDelta: 0.6,
    pe: 18.9,
    trustBuyDays: 5,
    instNet5d: 19200,
    bigHolderDelta: 0.88,
    marginRatio: 12.6,
    maAlign: 'bullish_all',
    volRatio: 1.74,
    bias20: 5.2,
    momentum: 'golden_strong',
    history: buildSeries(308, 10.4, 0.016, 47)
  },
  {
    code: '3665',
    name: '貿聯-KY',
    sector: '高速傳輸線材',
    price: 618,
    changePct: 4.22,
    revYoY: 29.5,
    epsYoY: 49.3,
    gmDelta: 2.6,
    pe: 23.1,
    trustBuyDays: 7,
    instNet5d: 3840,
    bigHolderDelta: 1.38,
    marginRatio: 13.5,
    maAlign: 'bullish_all',
    volRatio: 2.08,
    bias20: 7.9,
    momentum: 'golden_strong',
    history: buildSeries(618, 15.1, 0.02, 53)
  },
  {
    code: '1519',
    name: '華城',
    sector: '重電綠能',
    price: 692,
    changePct: 3.44,
    revYoY: 55.3,
    epsYoY: 71.2,
    gmDelta: 2.8,
    pe: 29.4,
    trustBuyDays: 4,
    instNet5d: 2650,
    bigHolderDelta: 0.94,
    marginRatio: 22.8,
    maAlign: 'bullish_short',
    volRatio: 1.92,
    bias20: 6.4,
    momentum: 'golden_strong',
    history: buildSeries(692, 12.2, 0.026, 59)
  },
  {
    code: '2454',
    name: '聯發科',
    sector: 'IC 設計',
    price: 1365,
    changePct: 1.49,
    revYoY: 22.4,
    epsYoY: 31.6,
    gmDelta: 1.1,
    pe: 20.2,
    trustBuyDays: 5,
    instNet5d: 4920,
    bigHolderDelta: 0.55,
    marginRatio: 6.2,
    maAlign: 'bullish_all',
    volRatio: 1.32,
    bias20: 3.8,
    momentum: 'bullish_hold',
    history: buildSeries(1365, 7.8, 0.014, 61)
  },
  {
    code: '3324',
    name: '雙鴻',
    sector: 'AI 散熱模組',
    price: 742,
    changePct: 2.63,
    revYoY: 31.8,
    epsYoY: 41.5,
    gmDelta: 1.3,
    pe: 25.8,
    trustBuyDays: 3,
    instNet5d: 1840,
    bigHolderDelta: 0.64,
    marginRatio: 21.5,
    maAlign: 'bullish_short',
    volRatio: 1.62,
    bias20: 5.9,
    momentum: 'bullish_hold',
    history: buildSeries(742, 9.1, 0.022, 67)
  },
  {
    code: '2317',
    name: '鴻海',
    sector: 'AI 伺服器',
    price: 212,
    changePct: 1.68,
    revYoY: 18.6,
    epsYoY: 24.5,
    gmDelta: 0.4,
    pe: 15.8,
    trustBuyDays: 4,
    instNet5d: 32500,
    bigHolderDelta: 0.48,
    marginRatio: 10.9,
    maAlign: 'bullish_short',
    volRatio: 1.41,
    bias20: 3.4,
    momentum: 'bullish_hold',
    history: buildSeries(212, 6.5, 0.015, 71)
  },
  {
    code: '3661',
    name: '世芯-KY',
    sector: 'IC 設計',
    price: 2840,
    changePct: 6.17,
    revYoY: 36.4,
    epsYoY: 48.0,
    gmDelta: 0.8,
    pe: 28.6,
    trustBuyDays: 6,
    instNet5d: 1580,
    bigHolderDelta: 1.52,
    marginRatio: 19.4,
    maAlign: 'bullish_short',
    volRatio: 2.45,
    bias20: 10.2,
    momentum: 'golden_strong',
    history: buildSeries(2840, 17.5, 0.028, 73)
  },
  {
    code: '2308',
    name: '台達電',
    sector: 'AI 電源管理',
    price: 416,
    changePct: 1.22,
    revYoY: 16.2,
    epsYoY: 21.8,
    gmDelta: 1.4,
    pe: 24.0,
    trustBuyDays: 4,
    instNet5d: 6100,
    bigHolderDelta: 0.35,
    marginRatio: 5.4,
    maAlign: 'bullish_all',
    volRatio: 1.18,
    bias20: 2.9,
    momentum: 'bullish_hold',
    history: buildSeries(416, 5.4, 0.012, 79)
  },
  {
    code: '3363',
    name: '上詮',
    sector: '矽光子 / CPO',
    price: 248,
    changePct: 7.36,
    revYoY: 19.5,
    epsYoY: 14.0,
    gmDelta: 0.7,
    pe: 58.0,
    trustBuyDays: 3,
    instNet5d: 2950,
    bigHolderDelta: 1.74,
    marginRatio: 34.2,
    maAlign: 'bullish_all',
    volRatio: 2.85,
    bias20: 15.8,
    momentum: 'golden_strong',
    history: buildSeries(248, 24.0, 0.032, 83)
  },
  {
    code: '3231',
    name: '緯創',
    sector: 'AI 伺服器',
    price: 118.5,
    changePct: -0.84,
    revYoY: 24.1,
    epsYoY: 28.4,
    gmDelta: 0.3,
    pe: 16.4,
    trustBuyDays: 2,
    instNet5d: 4200,
    bigHolderDelta: 0.22,
    marginRatio: 18.9,
    maAlign: 'consolidation',
    volRatio: 0.94,
    bias20: 1.2,
    momentum: 'neutral',
    history: buildSeries(118.5, 2.4, 0.017, 89)
  },
  {
    code: '2603',
    name: '長榮',
    sector: '航運貨櫃',
    price: 218.5,
    changePct: -1.58,
    revYoY: 12.8,
    epsYoY: 19.5,
    gmDelta: -0.6,
    pe: 7.4,
    trustBuyDays: 1,
    instNet5d: -3100,
    bigHolderDelta: -0.35,
    marginRatio: 15.1,
    maAlign: 'consolidation',
    volRatio: 0.88,
    bias20: -1.4,
    momentum: 'neutral',
    history: buildSeries(218.5, -2.1, 0.019, 97)
  },
  {
    code: '2002',
    name: '中鋼',
    sector: '傳統鋼鐵',
    price: 21.4,
    changePct: -1.16,
    revYoY: -6.4,
    epsYoY: -18.0,
    gmDelta: -1.2,
    pe: 42.0,
    trustBuyDays: 0,
    instNet5d: -14800,
    bigHolderDelta: -0.62,
    marginRatio: 8.4,
    maAlign: 'bearish',
    volRatio: 0.72,
    bias20: -4.2,
    momentum: 'death',
    history: buildSeries(21.4, -6.8, 0.011, 101)
  }
];

/**
 * 嘗試從臺灣證券交易所 OpenAPI 同步即時盤後收盤價與漲跌
 * 若因網路離線或跨網域限制失敗，回傳 { ok: false, reason } 並保留現有離線資料。
 */
export async function fetchTwseLivePrices(stockList) {
  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), 7000);

  try {
    const res = await fetch('https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL', {
      signal: controller.signal,
      headers: { Accept: 'application/json' }
    });
    clearTimeout(timeoutId);

    if (!res.ok) {
      return { ok: false, reason: `HTTP ${res.status}` };
    }

    const rows = await res.json();
    if (!Array.isArray(rows) || rows.length === 0) {
      return { ok: false, reason: '證交所回傳資料為空' };
    }

    const map = new Map();
    for (const row of rows) {
      if (row.Code) map.set(String(row.Code).trim(), row);
    }

    let updatedCount = 0;
    const updatedStocks = stockList.map((stock) => {
      const hit = map.get(stock.code);
      if (!hit) return stock;

      const close = parseFloat(String(hit.ClosingPrice || '').replace(/,/g, ''));
      const change = parseFloat(String(hit.Change || '').replace(/,/g, ''));
      if (!Number.isFinite(close) || close <= 0) return stock;

      const prev = Number.isFinite(change) ? close - change : close;
      const pct = prev > 0 ? Number(((change / prev) * 100).toFixed(2)) : stock.changePct;
      updatedCount += 1;

      const nextHistory = Array.isArray(stock.history) && stock.history.length >= 2
        ? [...stock.history.slice(0, -1), close]
        : buildSeries(close, pct * 2, 0.018, Number(stock.code) || 7);

      return {
        ...stock,
        price: close,
        changePct: pct,
        history: nextHistory
      };
    });

    return {
      ok: true,
      updatedCount,
      stocks: updatedStocks,
      syncedAt: new Date().toLocaleTimeString('zh-TW', { hour: '2-digit', minute: '2-digit' })
    };
  } catch (err) {
    clearTimeout(timeoutId);
    return {
      ok: false,
      reason: err.name === 'AbortError' ? '連線逾時' : '無法跨網域存取證交所 API（已維持離線資料）'
    };
  }
}
