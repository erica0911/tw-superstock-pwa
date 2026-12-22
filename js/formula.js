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

  const hasManualBigHolder =
    stock.bigHolderDelta !== null &&
    stock.bigHolderDelta !== undefined &&
    Number.isFinite(Number(stock.bigHolderDelta));

  // ==================== 一、基本面 (滿分 100) ====================
  let fRev = 0;
  let fRevMax = hasManualFundamental ? 35 : 70;
  let fEps = 0;
  let fGm = 0;
  let fPe = 0;
  let fPeMax = hasManualFundamental ? 15 : 30;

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
  } else {
    // 100% 官方真實數據模式（無推估項）：月營收 YoY (70分) + 官方本益比 PE (30分)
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

  const fundamentalScore = clamp(Math.round(fRev + fEps + fGm + fPe), 0, 100);

  // ==================== 二、籌碼面 (滿分 100) ====================
  let cTrust = 0;
  let cTrustMax = hasManualBigHolder ? 35 : 45;
  let cInst = 0;
  let cInstMax = hasManualBigHolder ? 25 : 35;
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
    // 100% 官方真實數據模式（無推估項）：投信連買 (45分) + 5日三大法人 (35分) + 融資使用率 (20分)
    if (stock.trustBuyDays >= 7) cTrust = 45;
    else if (stock.trustBuyDays >= 5) cTrust = 37;
    else if (stock.trustBuyDays >= 3) cTrust = 28;
    else if (stock.trustBuyDays >= 1) cTrust = 15;

    if (stock.instNet5d >= 5000) cInst = 35;
    else if (stock.instNet5d >= 1500) cInst = 29;
    else if (stock.instNet5d >= 300) cInst = 21;
    else if (stock.instNet5d > 0) cInst = 12;

    if (stock.marginRatio <= 12) cMargin = 20;
    else if (stock.marginRatio <= 20) cMargin = 16;
    else if (stock.marginRatio <= 30) cMargin = 9;
    else cMargin = 4;
  }

  const chipsScore = clamp(Math.round(cTrust + cInst + cBig + cMargin), 0, 100);

  // ==================== 三、技術面 (滿分 100) ====================
  // 9. 均線多頭排列結構 (35分)
  const maMap = {
    bullish_all: { pts: 35, label: '四線多頭排列' },
    bullish_short: { pts: 24, label: '短均翻揚站月線' },
    consolidation: { pts: 12, label: '均線糾結整理' },
    bearish: { pts: 0, label: '空頭排列' }
  };
  const maInfo = maMap[stock.maAlign] || maMap.consolidation;
  const tMa = maInfo.pts;

  // 10. 成交量比放大倍數 (25分)
  let tVol = 0;
  if (stock.volRatio >= 1.8 && stock.volRatio <= 3.5) tVol = 25;
  else if (stock.volRatio > 3.5) tVol = 20; // 爆巨量稍減分防隔日沖
  else if (stock.volRatio >= 1.3) tVol = 18;
  else if (stock.volRatio >= 1.0) tVol = 11;
  else tVol = 5;

  // 11. 20日均線乖離率檢核 (15分：適度強勢最佳，過熱扣分)
  let tBias = 0;
  if (stock.bias20 >= 2 && stock.bias20 <= 10) tBias = 15;
  else if (stock.bias20 > 10 && stock.bias20 <= 14) tBias = 10;
  else if (stock.bias20 >= 0 && stock.bias20 < 2) tBias = 11;
  else if (stock.bias20 > 14) tBias = 4; // 乖離過大追高風險
  else tBias = 3;

  // 12. KD / MACD 動能狀態 (25分)
  const momMap = {
    golden_strong: { pts: 25, label: 'KD/MACD 雙金叉' },
    bullish_hold: { pts: 20, label: '高檔鈍化續強' },
    neutral: { pts: 10, label: '動能中性整理' },
    death: { pts: 0, label: '指標轉弱死叉' }
  };
  const momInfo = momMap[stock.momentum] || momMap.neutral;
  const tMom = momInfo.pts;

  const technicalScore = clamp(Math.round(tMa + tVol + tBias + tMom), 0, 100);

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
    { label: '營收爆發', value: Math.round((fRev / fRevMax) * 100) },
    hasManualFundamental
      ? { label: '獲利品質', value: Math.round(((fEps + fGm) / 50) * 100) }
      : { label: '估值合理', value: Math.round((fPe / fPeMax) * 100) },
    { label: '投信籌碼', value: Math.round(((cTrust + cInst) / (cTrustMax + cInstMax)) * 100) },
    hasManualBigHolder
      ? { label: '大戶安定', value: Math.round(((cBig + cMargin) / 40) * 100) }
      : { label: '融資安定', value: Math.round((cMargin / cMarginMax) * 100) },
    { label: '均線結構', value: Math.round(((tMa + tBias) / 50) * 100) },
    { label: '量價動能', value: Math.round(((tVol + tMom) / 50) * 100) }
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
      label: '近 5 日三大法人買超',
      valueText: `${stock.instNet5d >= 0 ? '+' : ''}${Number(stock.instNet5d || 0).toLocaleString()} 張`,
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
      maxPoints: 35,
      status: statusFromRatio(tMa, 35)
    },
    {
      pillar: '技術面',
      label: '成交量比 (對 5 日均量)',
      valueText: `${Number(stock.volRatio || 0).toFixed(2)}x`,
      points: tVol,
      maxPoints: 25,
      status: statusFromRatio(tVol, 25)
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
      maxPoints: 25,
      status: statusFromRatio(tMom, 25)
    }
  );

  // V5 回測驗證高勝率狙擊檢核 (4 大防線)
  const sniperChecks = [
    {
      key: 'balance',
      label: '三維均衡共振 (基≥60 / 籌≥65 / 技≥60)',
      pass: fundamentalScore >= 60 && chipsScore >= 65 && technicalScore >= 60
    },
    {
      key: 'trust',
      label: '投信連續買超確認 (≥3日)',
      pass: stock.trustBuyDays >= 3
    },
    {
      key: 'bias',
      label: '乖離防追高安全區 (0% ~ 11%)',
      pass: stock.bias20 >= 0 && stock.bias20 <= 11
    },
    {
      key: 'trend',
      label: '多頭均線結構 (站上月線)',
      pass: stock.maAlign === 'bullish_all' || stock.maAlign === 'bullish_short'
    }
  ];
  const sniperPassCount = sniperChecks.filter((c) => c.pass).length;
  const isSniperQualified = totalScore >= 80 && sniperPassCount === sniperChecks.length;

  // 黃金回測第二買點：多頭結構 + 投信/法人支撐 + 量縮整理或貼近短均線 (乖離 0%~5.5%)
  const isPullbackSignal = Boolean(
    stock.pullbackSignal ||
    (
      (stock.maAlign === 'bullish_all' || stock.maAlign === 'bullish_short') &&
      (stock.trustBuyDays >= 2 || stock.instNet5d > 500) &&
      stock.bias20 >= -1.0 && stock.bias20 <= 5.5 &&
      stock.volRatio <= 1.35
    )
  );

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
    isPullbackSignal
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
