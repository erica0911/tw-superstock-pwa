/**
 * 台股飆股必勝方程式 — 三維 12 因子量化評分引擎與台股風控計算模組
 */

export const STRATEGY_PRESETS = {
  allround: {
    name: '全能飆股',
    weights: { fundamental: 35, chips: 35, technical: 30 }
  },
  institutional: {
    name: '投信認養',
    weights: { fundamental: 25, chips: 55, technical: 20 }
  },
  revenue: {
    name: '營收爆發',
    weights: { fundamental: 55, chips: 25, technical: 20 }
  },
  breakout: {
    name: '帶量突破',
    weights: { fundamental: 20, chips: 25, technical: 55 }
  }
};

function clamp(val, min, max) {
  return Math.max(min, Math.min(max, val));
}

function statusFromRatio(points, maxPoints) {
  const ratio = points / maxPoints;
  if (ratio >= 0.72) return 'pass';
  if (ratio >= 0.4) return 'warn';
  return 'fail';
}

/**
 * 評估單一台股標的，回傳總分、評級、三大維度得分、六角雷達數值與 12 項因子明細
 */
export function evaluateStock(stock, rawWeights = STRATEGY_PRESETS.allround.weights) {
  const sumW = (rawWeights.fundamental || 0) + (rawWeights.chips || 0) + (rawWeights.technical || 0);
  const wF = sumW > 0 ? rawWeights.fundamental / sumW : 0.35;
  const wC = sumW > 0 ? rawWeights.chips / sumW : 0.35;
  const wT = sumW > 0 ? rawWeights.technical / sumW : 0.30;

  const hasManualFundamental =
    stock.epsYoY !== null &&
    stock.epsYoY !== undefined &&
    Number.isFinite(Number(stock.epsYoY)) &&
    stock.gmDelta !== null &&
    stock.gmDelta !== undefined &&
    Number.isFinite(Number(stock.gmDelta));

  const hasRevAccel =
    !hasManualFundamental &&
    stock.cumRevYoY !== null &&
    stock.cumRevYoY !== undefined &&
    Number.isFinite(Number(stock.cumRevYoY));

  const hasManualBigHolder =
    stock.bigHolderDelta !== null &&
    stock.bigHolderDelta !== undefined &&
    Number.isFinite(Number(stock.bigHolderDelta));

  const hasTrustCapRatio =
    !hasManualBigHolder &&
    stock.trustCapitalRatio5d !== null &&
    stock.trustCapitalRatio5d !== undefined &&
    Number.isFinite(Number(stock.trustCapitalRatio5d));

  // ==================== 一、基本面 (滿分 100) ====================
  let fRev = 0;
  let fRevMax = hasManualFundamental ? 35 : hasRevAccel ? 50 : 70;
  let fAccel = 0;
  let fEps = 0;
  let fGm = 0;
  let fPe = 0;
  let fPeMax = hasManualFundamental ? 15 : hasRevAccel ? 25 : 30;

  if (hasManualFundamental) {
    if (stock.revYoY >= 40) fRev = 35;
    else if (stock.revYoY >= 25) fRev = 29;
    else if (stock.revYoY >= 15) fRev = 22;
    else if (stock.revYoY >= 5) fRev = 14;
    else if (stock.revYoY > 0) fRev = 8;

    if (stock.epsYoY >= 50) fEps = 30;
    else if (stock.epsYoY >= 30) fEps = 25;
    else if (stock.epsYoY >= 15) fEps = 19;
    else if (stock.epsYoY > 0) fEps = 11;

    if (stock.gmDelta >= 2.0) fGm = 20;
    else if (stock.gmDelta >= 1.0) fGm = 16;
    else if (stock.gmDelta >= 0.3) fGm = 12;
    else if (stock.gmDelta >= 0) fGm = 7;

    if (stock.pe > 0 && stock.pe <= 22) fPe = 15;
    else if (stock.pe > 22 && stock.pe <= 30) fPe = 12;
    else if (stock.pe > 30 && stock.pe <= 40) fPe = 8;
    else if (stock.pe > 40) fPe = 4;
  } else if (hasRevAccel) {
    // V6 100% 官方真實數據模式（FinLab 實證營收加速動能）：月營收 YoY (50) + 營收加速動能 (25) + PE (25)
    if (stock.revYoY >= 40) fRev = 50;
    else if (stock.revYoY >= 25) fRev = 42;
    else if (stock.revYoY >= 15) fRev = 33;
    else if (stock.revYoY >= 5) fRev = 21;
    else if (stock.revYoY > 0) fRev = 12;

    const cum = Number(stock.cumRevYoY);
    const momOk = stock.revMoM === null || stock.revMoM === undefined || Number(stock.revMoM) > 0;
    if (stock.revYoY >= 20 && stock.revYoY > cum && momOk) fAccel = 25;
    else if (stock.revYoY >= 15 && (stock.revYoY > cum || cum >= 20)) fAccel = 19;
    else if (cum >= 10) fAccel = 12;
    else if (cum > 0) fAccel = 6;

    if (stock.pe > 0 && stock.pe <= 22) fPe = 25;
    else if (stock.pe > 22 && stock.pe <= 30) fPe = 20;
    else if (stock.pe > 30 && stock.pe <= 40) fPe = 14;
    else if (stock.pe > 40) fPe = 7;
  } else {
    // 100% 官方真實數據模式（無累計營收時）：月營收 YoY (70分) + 官方本益比 PE (30分)
    if (stock.revYoY >= 40) fRev = 70;
    else if (stock.revYoY >= 25) fRev = 58;
    else if (stock.revYoY >= 15) fRev = 44;
    else if (stock.revYoY >= 5) fRev = 28;
    else if (stock.revYoY > 0) fRev = 16;

    if (stock.pe > 0 && stock.pe <= 22) fPe = 30;
    else if (stock.pe > 22 && stock.pe <= 30) fPe = 24;
    else if (stock.pe > 30 && stock.pe <= 40) fPe = 16;
    else if (stock.pe > 40) fPe = 8;
  }

  const fundamentalScore = clamp(Math.round(fRev + fAccel + fEps + fGm + fPe), 0, 100);

  // ==================== 二、籌碼面 (滿分 100) ====================
  let cTrust = 0;
  let cTrustMax = 35;
  let cInst = 0;
  let cInstMax = hasManualBigHolder ? 25 : 45;
  let cBig = 0;
  let cMargin = 0;
  let cMarginMax = hasManualBigHolder ? 15 : 20;

  if (hasManualBigHolder) {
    if (stock.trustBuyDays >= 7) cTrust = 35;
    else if (stock.trustBuyDays >= 5) cTrust = 29;
    else if (stock.trustBuyDays >= 3) cTrust = 22;
    else if (stock.trustBuyDays >= 1) cTrust = 12;

    if (stock.instNet5d >= 5000) cInst = 25;
    else if (stock.instNet5d >= 1500) cInst = 21;
    else if (stock.instNet5d >= 300) cInst = 15;
    else if (stock.instNet5d > 0) cInst = 9;

    if (stock.bigHolderDelta >= 1.2) cBig = 25;
    else if (stock.bigHolderDelta >= 0.6) cBig = 20;
    else if (stock.bigHolderDelta >= 0.2) cBig = 14;
    else if (stock.bigHolderDelta > 0) cBig = 8;

    if (stock.marginRatio <= 12) cMargin = 15;
    else if (stock.marginRatio <= 20) cMargin = 12;
    else if (stock.marginRatio <= 30) cMargin = 7;
    else cMargin = 3;
  } else {
    // V6 100% 官方真實數據模式：投信連買 (35) + 法人買超／5日投本比 (45) + 融資使用率 (20)
    if (stock.trustBuyDays >= 7) cTrust = 35;
    else if (stock.trustBuyDays >= 5) cTrust = 29;
    else if (stock.trustBuyDays >= 3) cTrust = 22;
    else if (stock.trustBuyDays >= 1) cTrust = 12;

    let cInstLots = 0;
    if (stock.instNet5d >= 5000) cInstLots = 45;
    else if (stock.instNet5d >= 1500) cInstLots = 37;
    else if (stock.instNet5d >= 300) cInstLots = 27;
    else if (stock.instNet5d > 0) cInstLots = 15;

    let cInstCap = 0;
    if (hasTrustCapRatio) {
      const tcr = Number(stock.trustCapitalRatio5d);
      if (tcr >= 0.45) cInstCap = 45;
      else if (tcr >= 0.25) cInstCap = 38;
      else if (tcr >= 0.12) cInstCap = 29;
      else if (tcr > 0) cInstCap = 17;
    }
    cInst = Math.max(cInstLots, cInstCap);
    if (stock.coBuy) cInst = Math.min(45, cInst + 4);

    if (stock.marginRatio <= 12) cMargin = 20;
    else if (stock.marginRatio <= 20) cMargin = 16;
    else if (stock.marginRatio <= 30) cMargin = 9;
    else cMargin = 4;
  }

  const chipsScore = clamp(Math.round(cTrust + cInst + cBig + cMargin), 0, 100);

  // ==================== 三、技術面 (滿分 100) ====================
  // 均線多頭排列結構 (30分)
  const maMap = {
    bullish_all: { pts: 30, label: '四線多頭排列' },
    bullish_short: { pts: 21, label: '短均翻揚站月線' },
    consolidation: { pts: 10, label: '均線糾結整理' },
    bearish: { pts: 0, label: '空頭排列' }
  };
  const maInfo = maMap[stock.maAlign] || maMap.consolidation;
  const tMa = maInfo.pts;

  // 成交量價結構 (20分：VCP／黃金回測之良性量縮給予正向分數)
  let tVol = 0;
  if (stock.vcpSignal || stock.pullbackSignal) {
    if (stock.volRatio >= 0.55 && stock.volRatio <= 1.25) tVol = 20;
    else if (stock.volRatio <= 2.2) tVol = 16;
    else tVol = 12;
  } else {
    if (stock.volRatio >= 1.6 && stock.volRatio <= 3.5) tVol = 20;
    else if (stock.volRatio > 3.5) tVol = 16;
    else if (stock.volRatio >= 1.25) tVol = 15;
    else if (stock.volRatio >= 0.95) tVol = 10;
    else tVol = 5;
  }

  // 20日均線乖離率檢核 (15分：防追高鐵律，>11.5% 明顯扣分)
  let tBias = 0;
  if (stock.bias20 >= 1 && stock.bias20 <= 9.5) tBias = 15;
  else if (stock.bias20 > 9.5 && stock.bias20 <= 11.5) tBias = 10;
  else if (stock.bias20 >= -0.5 && stock.bias20 < 1) tBias = 11;
  else if (stock.bias20 > 11.5) tBias = 3;
  else tBias = 2;

  // KD / MACD 動能狀態 (20分)
  const momMap = {
    golden_strong: { pts: 20, label: 'KD/MACD 雙金叉' },
    bullish_hold: { pts: 16, label: '高檔鈍化續強' },
    neutral: { pts: 8, label: '動能中性整理' },
    death: { pts: 0, label: '指標轉弱死叉' }
  };
  const momInfo = momMap[stock.momentum] || momMap.neutral;
  const tMom = momInfo.pts;

  // O'Neil RS 相對強弱評級 / Minervini VCP 波動收縮 (15分)
  const hasRs = stock.rsRating !== null && stock.rsRating !== undefined && Number.isFinite(Number(stock.rsRating));
  let tRs = 0;
  if (stock.vcpSignal) tRs = 15;
  else if (hasRs) {
    const rs = Number(stock.rsRating);
    if (rs >= 85) tRs = 15;
    else if (rs >= 70) tRs = 12;
    else if (rs >= 50) tRs = 7;
    else tRs = 3;
  } else {
    tRs = stock.rsBeatMarket ? 11 : 5;
  }

  const technicalScore = clamp(Math.round(tMa + tVol + tBias + tMom + tRs), 0, 100);

  // ==================== 加權綜合得分與評級 ====================
  const totalScore = Math.round(
    fundamentalScore * wF + chipsScore * wC + technicalScore * wT
  );

  let grade = 'D';
  let verdict = '三維動能偏弱或籌碼渙散，建議觀望避開，等待結構翻多。';
  if (totalScore >= 85) {
    grade = 'S';
    verdict = '基本面、投信籌碼與帶量技術面全面共振，符合台股主升段飆股必勝結構！';
  } else if (totalScore >= 75) {
    grade = 'A';
    verdict = '具備強勢股核心條件，建議追蹤關鍵支撐與量能續航，嚴守停損紀律。';
  } else if (totalScore >= 65) {
    grade = 'B';
    verdict = '部分維度表現亮眼但尚未完全共振，可列入觀察名單等待補量轉強。';
  } else if (totalScore >= 50) {
    grade = 'C';
    verdict = '目前處於區間整理或單一指標偏弱，暫不具備高勝率波段進場優勢。';
  }

  // 六維雷達圖資料 (0-100)
  const radarAxes = [
    { label: '營收爆發', value: Math.round(((fRev + fAccel) / (fRevMax + (hasRevAccel ? 25 : 0))) * 100) },
    hasManualFundamental
      ? { label: '獲利品質', value: Math.round(((fEps + fGm) / 50) * 100) }
      : { label: '估值合理', value: Math.round((fPe / fPeMax) * 100) },
    { label: '投信籌碼', value: Math.round(((cTrust + cInst) / (cTrustMax + cInstMax)) * 100) },
    hasManualBigHolder
      ? { label: '大戶安定', value: Math.round(((cBig + cMargin) / 40) * 100) }
      : { label: '融資安定', value: Math.round((cMargin / cMarginMax) * 100) },
    { label: '均線結構', value: Math.round(((tMa + tBias) / 45) * 100) },
    { label: 'RS/量能', value: Math.round(((tVol + tMom + tRs) / 55) * 100) }
  ];

  // 官方真實量化因子明細（僅列出具備真實數值之因子，絕不含推估假值）
  const factors = [
    {
      pillar: '基本面',
      label: '月營收年增率 (YoY)',
      valueText: `${stock.revYoY >= 0 ? '+' : ''}${Number(stock.revYoY || 0).toFixed(1)}%`,
      points: fRev,
      maxPoints: fRevMax,
      status: statusFromRatio(fRev, fRevMax)
    }
  ];

  if (hasRevAccel) {
    const cumTxt = `${Number(stock.cumRevYoY) >= 0 ? '+' : ''}${Number(stock.cumRevYoY).toFixed(1)}%`;
    const momTxt =
      stock.revMoM !== null && stock.revMoM !== undefined
        ? ` / MoM ${Number(stock.revMoM) >= 0 ? '+' : ''}${Number(stock.revMoM).toFixed(1)}%`
        : '';
    factors.push({
      pillar: '基本面',
      label: '營收加速動能 (累計YoY)',
      valueText: `${stock.revAccelerating ? '🚀 加速・' : ''}累計 ${cumTxt}${momTxt}`,
      points: fAccel,
      maxPoints: 25,
      status: statusFromRatio(fAccel, 25)
    });
  }

  if (hasManualFundamental) {
    factors.push(
      {
        pillar: '基本面',
        label: '近季 EPS 年增率',
        valueText: `${stock.epsYoY >= 0 ? '+' : ''}${Number(stock.epsYoY).toFixed(1)}%`,
        points: fEps,
        maxPoints: 30,
        status: statusFromRatio(fEps, 30)
      },
      {
        pillar: '基本面',
        label: '毛利率季變動',
        valueText: `${stock.gmDelta >= 0 ? '+' : ''}${Number(stock.gmDelta).toFixed(1)} pt`,
        points: fGm,
        maxPoints: 20,
        status: statusFromRatio(fGm, 20)
      }
    );
  }

  const instLabel = hasTrustCapRatio
    ? `近 5 日法人買超 / 投本比 (${Number(stock.trustCapitalRatio5d).toFixed(2)}%)`
    : '近 5 日三大法人買超';
  const instValTxt = `${stock.instNet5d >= 0 ? '+' : ''}${Number(stock.instNet5d || 0).toLocaleString()} 張${stock.coBuy ? '・土洋合買' : ''}`;

  factors.push(
    {
      pillar: '基本面',
      label: '官方本益比 (PE)',
      valueText: Number(stock.pe) > 0 ? `${Number(stock.pe).toFixed(1)}x` : '無/虧損',
      points: fPe,
      maxPoints: fPeMax,
      status: statusFromRatio(fPe, fPeMax)
    },
    {
      pillar: '籌碼面',
      label: '投信連續買超天數',
      valueText: `${stock.trustBuyDays} 日`,
      points: cTrust,
      maxPoints: cTrustMax,
      status: statusFromRatio(cTrust, cTrustMax)
    },
    {
      pillar: '籌碼面',
      label: instLabel,
      valueText: instValTxt,
      points: cInst,
      maxPoints: cInstMax,
      status: statusFromRatio(cInst, cInstMax)
    }
  );

  if (hasManualBigHolder) {
    factors.push({
      pillar: '籌碼面',
      label: '400 張大戶週變動',
      valueText: `${stock.bigHolderDelta >= 0 ? '+' : ''}${Number(stock.bigHolderDelta).toFixed(2)}%`,
      points: cBig,
      maxPoints: 25,
      status: statusFromRatio(cBig, 25)
    });
  }

  const rsValText = stock.vcpSignal
    ? `⚡ VCP 收縮${hasRs ? `・RS ${stock.rsRating}` : ''}`
    : hasRs
      ? `RS ${stock.rsRating}${Number.isFinite(Number(stock.rsAlpha20d)) ? ` (對大盤 ${Number(stock.rsAlpha20d) >= 0 ? '+' : ''}${Number(stock.rsAlpha20d).toFixed(1)}%)` : ''}`
      : stock.rsBeatMarket
        ? '跑贏大盤'
        : '落後大盤';

  factors.push(
    {
      pillar: '籌碼面',
      label: '融資使用率安定度',
      valueText: `${Number(stock.marginRatio || 0).toFixed(1)}%`,
      points: cMargin,
      maxPoints: cMarginMax,
      status: statusFromRatio(cMargin, cMarginMax)
    },
    {
      pillar: '技術面',
      label: '均線多頭排列結構',
      valueText: maInfo.label,
      points: tMa,
      maxPoints: 30,
      status: statusFromRatio(tMa, 30)
    },
    {
      pillar: '技術面',
      label: '成交量比 (對 5 日均量)',
      valueText: `${Number(stock.volRatio || 0).toFixed(2)}x`,
      points: tVol,
      maxPoints: 20,
      status: statusFromRatio(tVol, 20)
    },
    {
      pillar: '技術面',
      label: '20 日均線乖離率',
      valueText: `${Number(stock.bias20 || 0) >= 0 ? '+' : ''}${Number(stock.bias20 || 0).toFixed(1)}%`,
      points: tBias,
      maxPoints: 15,
      status: statusFromRatio(tBias, 15)
    },
    {
      pillar: '技術面',
      label: 'KD / MACD 動能',
      valueText: momInfo.label,
      points: tMom,
      maxPoints: 20,
      status: statusFromRatio(tMom, 20)
    },
    {
      pillar: '技術面',
      label: 'RS 相對強弱 / VCP 型態',
      valueText: rsValText,
      points: tRs,
      maxPoints: 15,
      status: statusFromRatio(tRs, 15)
    }
  );

  // V6 回測驗證高勝率狙擊檢核 (5 大防線)
  const trustPass = stock.trustBuyDays >= 3 || (hasTrustCapRatio && Number(stock.trustCapitalRatio5d) >= 0.2);
  const rsPass = !hasRs || Number(stock.rsRating) >= 60;
  const sniperChecks = [
    {
      key: 'balance',
      label: '三維均衡共振 (基≥60 / 籌≥65 / 技≥60)',
      pass: fundamentalScore >= 60 && chipsScore >= 65 && technicalScore >= 60
    },
    {
      key: 'trust',
      label: '投信連買 ≥3 日或 5 日投本比 ≥0.20%',
      pass: trustPass
    },
    {
      key: 'bias',
      label: '乖離防追高安全區 (-0.5% ~ 11%)',
      pass: stock.bias20 >= -0.5 && stock.bias20 <= 11
    },
    {
      key: 'trend',
      label: '多頭均線結構 (站上月線)',
      pass: stock.maAlign === 'bullish_all' || stock.maAlign === 'bullish_short'
    },
    {
      key: 'rs',
      label: 'RS 相對強弱領漲 (RS ≥ 60)',
      pass: rsPass
    }
  ];
  const sniperPassCount = sniperChecks.filter((c) => c.pass).length;
  const isSniperQualified = totalScore >= 80 && sniperPassCount === sniperChecks.length;

  // 黃金回測第二買點：多頭結構 + 投信/法人支撐 + 量縮整理或貼近短均線 (乖離 -1%~5.5%)
  const isPullbackSignal = Boolean(
    stock.pullbackSignal ||
    (
      (stock.maAlign === 'bullish_all' || stock.maAlign === 'bullish_short') &&
      (stock.trustBuyDays >= 2 || stock.instNet5d > 500 || (hasTrustCapRatio && Number(stock.trustCapitalRatio5d) >= 0.12)) &&
      stock.bias20 >= -1.0 && stock.bias20 <= 5.5 &&
      stock.volRatio <= 1.35
    )
  );

  const entryPlan = computeEntryPlan(stock);

  return {
    totalScore,
    grade,
    verdict,
    pillarScores: {
      fundamental: fundamentalScore,
      chips: chipsScore,
      technical: technicalScore
    },
    radarAxes,
    factors,
    sniperChecks,
    sniperPassCount,
    isSniperQualified,
    isPullbackSignal,
    isVcpSignal: Boolean(stock.vcpSignal),
    isRevAccelerating: Boolean(stock.revAccelerating),
    entryPlan
  };
}

export function twTickSize(price) {
  if (price < 10) return 0.01;
  if (price < 50) return 0.05;
  if (price < 100) return 0.1;
  if (price < 500) return 0.5;
  if (price < 1000) return 1.0;
  return 5.0;
}

export function roundTwTick(price, mode = 'nearest') {
  const p = Number(price);
  if (!Number.isFinite(p) || p <= 0) return 0;
  const tick = twTickSize(p);
  const ratio = p / tick;
  let steps;
  if (mode === 'down') steps = Math.floor(ratio + 1e-9);
  else if (mode === 'up') steps = Math.ceil(ratio - 1e-9);
  else steps = Math.round(ratio);
  let aligned = Number((steps * tick).toFixed(2));
  const tick2 = twTickSize(aligned);
  if (tick2 !== tick && mode === 'down') {
    aligned = Number((Math.floor(p / tick2 + 1e-9) * tick2).toFixed(2));
  }
  return aligned;
}

/**
 * 精準進場點位、VCP 樞紐、ATR 結構停損與 Chandelier 移動停利計算
 */
export function computeEntryPlan(stock) {
  const price = Number(stock.price) || 0;
  if (price <= 0) return null;

  const bias20Raw = Number(stock.bias20) || 0;
  const ma20 = Number(stock.ma20) || Number((price / (1 + bias20Raw / 100)).toFixed(2)) || price;
  const ma10 = Number(stock.ma10) || Number(((price + ma20) / 2).toFixed(2));
  const ma5 = Number(stock.ma5) || Number((price * 0.99).toFixed(2));
  const maAlign = stock.maAlign || 'consolidation';
  const volRatio = Number(stock.volRatio) || 1.0;
  const bias20 = ma20 > 0 ? Number((((price - ma20) / ma20) * 100).toFixed(2)) : bias20Raw;
  const pre = stock.entryPlan && typeof stock.entryPlan === 'object' ? stock.entryPlan : null;
  const atr14 = Number(pre?.atr14) || Number((price * 0.026).toFixed(2));
  const highest10 = Math.max(price, Number(pre?.highest10) || price);
  const trailingStopPrice =
    pre?.trailingStopPrice || roundTwTick(Math.min(price * 0.97, Math.max(ma10 * 0.99, highest10 - 2.2 * atr14)), 'down');

  // 若為空頭結構或跌破月線 > 1.5%
  if (maAlign === 'bearish' || (ma20 > 0 && price < ma20 * 0.985)) {
    const reclaim = roundTwTick(ma20, 'up');
    const entryLow = pre?.strategyType === 'reclaim' && pre.entryLow ? pre.entryLow : roundTwTick(ma20 * 0.995, 'down');
    let entryHigh = pre?.strategyType === 'reclaim' && pre.entryHigh ? pre.entryHigh : roundTwTick(ma20 * 1.015, 'up');
    if (entryHigh <= entryLow) entryHigh = roundTwTick(entryLow * 1.015, 'up');
    const stopLossPrice = pre?.stopLossPrice && pre.stopLossPrice < entryLow
      ? pre.stopLossPrice
      : roundTwTick(entryLow * 0.955, 'down');
    const targetPrice = pre?.targetPrice && pre.targetPrice > entryHigh
      ? pre.targetPrice
      : roundTwTick(entryHigh * 1.14, 'up');
    const mid = (entryLow + entryHigh) / 2;
    const rrAtZone = Number(((targetPrice - mid) / Math.max(0.01, mid - stopLossPrice)).toFixed(2));
    return {
      status: 'avoid',
      statusLabel: '⚪ 跌破月線暫觀望',
      strategyType: 'reclaim',
      basis: `待帶量站回月線 (${reclaim} 元) 轉強確認`,
      entryLow,
      entryHigh,
      maxChasePrice: entryHigh,
      stopLossPrice,
      trailingStopPrice,
      targetPrice,
      trustCost10d: pre?.trustCost10d || null,
      pivotPrice: pre?.pivotPrice || null,
      atr14,
      rrAtZone,
      rrAtCurrent: 0,
      actionNote: `目前位於月線 (${reclaim} 元) 下方偏弱整理，建議不接刀，待站回 ${entryLow}～${entryHigh} 元再評估。`
    };
  }

  let entryLow;
  let entryHigh;
  let stopLossPrice;
  let targetPrice;
  let maxChasePrice;
  let basis;
  let strategyType = pre?.strategyType || (stock.vcpSignal ? 'vcp' : 'pullback');
  const trustCost10d = pre?.trustCost10d || null;
  const pivotPrice = pre?.pivotPrice || stock.vcpPivot || null;
  const v5BiasCap = ma20 > 0 ? ma20 * 1.11 : price * 1.05;

  if (pre && pre.entryLow > 0 && pre.entryHigh > 0 && pre.stopLossPrice > 0 && pre.strategyType !== 'reclaim') {
    entryLow = pre.entryLow;
    entryHigh = pre.entryHigh;
    stopLossPrice = pre.stopLossPrice;
    targetPrice = pre.targetPrice || roundTwTick(entryHigh * 1.16, 'up');
    maxChasePrice = pre.maxChasePrice || roundTwTick(Math.max(entryHigh, Math.min((targetPrice + 2 * stopLossPrice) / 3, v5BiasCap)), 'down');
    basis = pre.basis || '均線支撐與籌碼成本區';
  } else {
    if (maAlign === 'bullish_all' && ma5 >= ma10 && ma10 >= ma20) {
      const safeTop = ma20 > 0 ? ma20 * 1.10 : ma5;
      const lowRaw = Math.max(ma20, Math.min(ma10, safeTop * 0.975));
      const highRaw = Math.min(Math.max(ma5, lowRaw * 1.02), safeTop, lowRaw * 1.045);
      entryLow = roundTwTick(lowRaw, 'down');
      entryHigh = roundTwTick(Math.max(highRaw, entryLow * 1.01), 'up');
      basis = ma5 <= safeTop * 1.01 ? '5MA～10MA 強勢支撐' : '10MA 強勢拉回支撐';
    } else {
      const lowRaw = Math.max(ma20 * 0.995, Math.min(ma10, ma20));
      const highRaw = Math.min(Math.max(ma5, ma10, lowRaw * 1.02), v5BiasCap * 0.99, lowRaw * 1.042);
      entryLow = roundTwTick(lowRaw, 'down');
      entryHigh = roundTwTick(Math.max(highRaw, entryLow * 1.01), 'up');
      basis = '10MA～20MA 波段支撐';
    }
    if (entryHigh <= entryLow) {
      entryHigh = roundTwTick(entryLow + twTickSize(entryLow) * 2, 'up');
    }
    const atrStop = entryLow - Math.max(0.85 * atr14, entryLow * 0.025);
    const ma20Stop = ma20 > 0 ? ma20 * 0.98 : atrStop;
    stopLossPrice = roundTwTick(Math.min(entryLow * 0.97, Math.max(Math.min(ma20Stop, atrStop), entryLow * 0.92)), 'down');
    const mid = (entryLow + entryHigh) / 2;
    const risk = Math.max(0.01, mid - stopLossPrice);
    targetPrice = roundTwTick(mid + Math.max(3.2 * atr14, risk * 2.8, mid * 0.16), 'up');
    const rr2Cap = (targetPrice + 2 * stopLossPrice) / 3;
    maxChasePrice = roundTwTick(Math.max(entryHigh, Math.min(rr2Cap, v5BiasCap)), 'down');
  }

  const midEntry = (entryLow + entryHigh) / 2;
  const rrAtZone = Number(((targetPrice - midEntry) / Math.max(0.01, midEntry - stopLossPrice)).toFixed(2));
  const curRisk = price - stopLossPrice;
  const curReward = targetPrice - price;
  const rrAtCurrent = curRisk > 0 && curReward > 0 ? Number((curReward / curRisk).toFixed(2)) : 0;

  let status;
  let statusLabel;
  let actionNote;

  if (bias20 > 11.5) {
    status = 'overheated';
    statusLabel = '🔴 乖離過熱勿追';
    actionNote = `月線正乖離達 ${bias20 >= 0 ? '+' : ''}${bias20.toFixed(1)}% 已過熱（不追價上限 ${maxChasePrice} 元），切勿追高，建議耐心等量縮拉回 ${entryLow}～${entryHigh} 元再接。`;
  } else if (strategyType === 'vcp' && price >= entryLow * 0.99 && price <= maxChasePrice) {
    status = 'in_zone';
    statusLabel = '⚡ VCP 壓縮黃金買區';
    actionNote = `偵測到 Minervini VCP 波動收斂與量縮洗盤，理想起漲布局區 ${entryLow}～${entryHigh} 元，緊湊防守停損 ${stopLossPrice} 元，預估風報比 ${Math.max(rrAtCurrent, rrAtZone).toFixed(1)}:1。`;
  } else if (strategyType === 'breakout' && price >= entryLow * 0.995 && price <= maxChasePrice) {
    status = 'breakout';
    statusLabel = '🔵 帶量突破買區';
    actionNote = `帶量突破 20 日箱型樞紐 ${pivotPrice || entryLow} 元，理想切入區 ${entryLow}～${entryHigh} 元，跌破 ${stopLossPrice} 元停損（風報比 ${Math.max(rrAtCurrent, rrAtZone).toFixed(1)}:1）。`;
  } else if (price >= entryLow * 0.993 && price <= entryHigh * 1.008) {
    status = 'in_zone';
    statusLabel = '🟢 現價位於理想買區';
    const volHint = volRatio <= 1.05 ? '（量縮惜售佳）' : '';
    actionNote = `現價正處於 ${basis}（${entryLow}～${entryHigh} 元）${volHint}，防守停損 ${stopLossPrice} 元，預估風報比 ${Math.max(rrAtCurrent, rrAtZone).toFixed(1)}:1。`;
  } else if (price < entryLow * 0.993 && price >= ma20 * 0.985) {
    status = 'in_zone';
    statusLabel = '🟢 回測月線防守買區';
    actionNote = `股價回測月線 ${roundTwTick(ma20)} 元深蹲支撐，靠近停損防線 ${stopLossPrice} 元，下檔風險極小（風報比 ${Math.max(rrAtCurrent, rrAtZone).toFixed(1)}:1）。`;
  } else if (price > maxChasePrice) {
    status = 'buyable_pullback';
    statusLabel = '🟡 高於追價線・等拉回買區';
    actionNote = `月線乖離 ${bias20 >= 0 ? '+' : ''}${bias20.toFixed(1)}% 尚屬健康，但現價高於 2:1 風報比追價上限 ${maxChasePrice} 元，建議不急追、掛單等回測 ${entryLow}～${entryHigh} 元承接（停損 ${stopLossPrice} 元）。`;
  } else {
    status = 'buyable_pullback';
    statusLabel = '🟡 等回測買區／小量試單';
    actionNote = `現價仍在不追價上限 ${maxChasePrice} 元內（現價風報比 ${rrAtCurrent.toFixed(1)}:1），最佳高勝率承接區為拉回 ${entryLow}～${entryHigh} 元（停損 ${stopLossPrice} 元）。`;
  }

  return {
    status,
    statusLabel,
    strategyType,
    basis,
    entryLow,
    entryHigh,
    maxChasePrice,
    stopLossPrice,
    trailingStopPrice,
    targetPrice,
    trustCost10d,
    pivotPrice,
    atr14,
    rrAtZone,
    rrAtCurrent,
    actionNote
  };
}

/**
 * 台股風控部位與損益精算引擎
 * 考量台灣法定手續費 0.1425% × 折數 (最低 20 元) 與證交稅 (0.3% / 當沖 0.15% / ETF 0.1%)
 */
export function calculateRiskPosition({
  capital,
  riskPct,
  entryPrice,
  stopPrice,
  targetPrice,
  feeDiscount,
  taxRate
}) {
  const FEE_RATE = 0.001425 * feeDiscount;

  if (entryPrice <= 0 || stopPrice <= 0 || capital <= 0) {
    return { valid: false, warning: '請輸入大於 0 的資金、進場價與停損價。' };
  }
  if (stopPrice >= entryPrice) {
    return { valid: false, warning: '防守停損價必須低於預計進場價，才能計算多單風險部位。' };
  }

  const maxRiskAmount = capital * (riskPct / 100);
  // 單股實際停損損失（含進出場手續費與證交稅估算）
  const perShareRisk = (entryPrice * (1 + FEE_RATE)) - (stopPrice * (1 - FEE_RATE - taxRate));
  const sharesByRisk = Math.floor(maxRiskAmount / perShareRisk);
  const sharesByCapital = Math.floor(capital / (entryPrice * (1 + FEE_RATE)));
  const recommendedShares = Math.max(0, Math.min(sharesByRisk, sharesByCapital));
  const recommendedLots = Math.floor(recommendedShares / 1000);

  // 若連 1 股都買不起或超過風險，仍以 recommendedShares 計算
  const activeShares = recommendedShares;
  const buyGross = activeShares * entryPrice;
  const buyFee = activeShares > 0 ? Math.max(20, Math.floor(buyGross * FEE_RATE)) : 0;
  const totalCost = buyGross + buyFee;

  // 觸及停損
  const stopGross = activeShares * stopPrice;
  const stopSellFee = activeShares > 0 ? Math.max(20, Math.floor(stopGross * FEE_RATE)) : 0;
  const stopTax = Math.floor(stopGross * taxRate);
  const stopNetProceeds = stopGross - stopSellFee - stopTax;
  const maxLoss = Math.max(0, totalCost - stopNetProceeds);

  // 達成停利
  const targetGross = activeShares * targetPrice;
  const targetSellFee = activeShares > 0 ? Math.max(20, Math.floor(targetGross * FEE_RATE)) : 0;
  const targetTax = Math.floor(targetGross * taxRate);
  const targetNetProceeds = targetGross - targetSellFee - targetTax;
  const targetProfit = targetNetProceeds - totalCost;

  // 損益兩平賣價
  const breakEvenPrice = (entryPrice * (1 + FEE_RATE)) / (1 - FEE_RATE - taxRate);

  // 風報比
  const lossPct = ((stopPrice - entryPrice) / entryPrice) * 100;
  const gainPct = ((targetPrice - entryPrice) / entryPrice) * 100;
  const rrRatio = maxLoss > 0 ? targetProfit / maxLoss : 0;

  let rrLabel = '風報比偏低（建議 ≥ 2:1 再出手）';
  if (rrRatio >= 2.5) rrLabel = '極佳風報比（符合飆股大賺小賠原則）';
  else if (rrRatio >= 1.8) rrLabel = '合格風報比（具備正向期望值）';

  return {
    valid: true,
    warning: targetPrice <= entryPrice ? '提示：目標停利價低於或等於進場價，請確認停利目標。' : '',
    recommendedShares,
    recommendedLots,
    totalCost,
    capitalUsagePct: (totalCost / capital) * 100,
    breakEvenPrice,
    maxLoss,
    targetProfit,
    roundTripFees: buyFee + targetSellFee + targetTax,
    lossPct,
    gainPct,
    rrRatio,
    rrLabel
  };
}
