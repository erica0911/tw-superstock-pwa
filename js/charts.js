/**
 * 純 SVG 金融視覺化圖表模組（零外部套件依賴、100% 離線渲染）
 */

function escapeSVG(str) {
  return String(str ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

/**
 * 20 日走勢迷你折線圖 (Sparkline)
 */
export function renderSparklineSVG(series = [], isUp = true) {
  if (!series || series.length < 2) return '';
  const w = 88;
  const h = 28;
  const pad = 3;
  const min = Math.min(...series);
  const max = Math.max(...series);
  const range = max - min || 1;

  const points = series.map((v, i) => {
    const x = pad + (i / (series.length - 1)) * (w - pad * 2);
    const y = h - pad - ((v - min) / range) * (h - pad * 2);
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  });

  const color = isUp ? 'var(--up)' : 'var(--down)';
  const lastPt = points[points.length - 1].split(',');

  return `
    <svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" fill="none" aria-hidden="true">
      <polyline points="${points.join(' ')}" stroke="${color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" />
      <circle cx="${lastPt[0]}" cy="${lastPt[1]}" r="2.3" fill="${color}" />
    </svg>
  `;
}

/**
 * 抽屜展開用：20 日走勢與 5MA 均線對照圖
 */
export function renderDetailPriceChartSVG(series = [], isUp = true) {
  if (!series || series.length < 2) return '';
  const w = 420;
  const h = 136;
  const padX = 10;
  const padY = 14;

  // 計算 5 日移動平均線
  const ma5 = series.map((_, i) => {
    const start = Math.max(0, i - 4);
    const slice = series.slice(start, i + 1);
    return slice.reduce((a, b) => a + b, 0) / slice.length;
  });

  const allVals = [...series, ...ma5];
  const min = Math.min(...allVals);
  const max = Math.max(...allVals);
  const range = max - min || 1;

  const toCoords = (arr) =>
    arr.map((v, i) => {
      const x = padX + (i / (arr.length - 1)) * (w - padX * 2);
      const y = h - padY - ((v - min) / range) * (h - padY * 2);
      return [x, y];
    });

  const priceCoords = toCoords(series);
  const maCoords = toCoords(ma5);

  const priceLine = priceCoords.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(' ');
  const maLine = maCoords.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(' ');
  const areaPath = `M ${priceCoords[0][0].toFixed(1)},${h - padY} L ${priceLine} L ${priceCoords[priceCoords.length - 1][0].toFixed(1)},${h - padY} Z`;

  const strokeColor = isUp ? 'var(--up)' : 'var(--down)';
  const fillBg = isUp ? 'var(--up-bg)' : 'var(--down-bg)';
  const last = priceCoords[priceCoords.length - 1];

  return `
    <svg viewBox="0 0 ${w} ${h}" width="100%" height="${h}" fill="none" role="img" aria-label="20日收盤價與5日均線走勢圖">
      <line x1="${padX}" y1="${padY}" x2="${w - padX}" y2="${padY}" stroke="var(--border)" stroke-dasharray="3 3" />
      <line x1="${padX}" y1="${h / 2}" x2="${w - padX}" y2="${h / 2}" stroke="var(--border)" stroke-dasharray="3 3" />
      <line x1="${padX}" y1="${h - padY}" x2="${w - padX}" y2="${h - padY}" stroke="var(--border)" />
      <path d="${areaPath}" fill="${fillBg}" />
      <polyline points="${maLine}" stroke="var(--gold)" stroke-width="1.6" stroke-dasharray="4 3" stroke-linecap="round" />
      <polyline points="${priceLine}" stroke="${strokeColor}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" />
      <circle cx="${last[0].toFixed(1)}" cy="${last[1].toFixed(1)}" r="3.8" fill="${strokeColor}" />
    </svg>
  `;
}

/**
 * 綜合必勝總分儀表環
 */
export function renderGaugeSVG(score, grade) {
  const size = 104;
  const stroke = 8;
  const r = (size - stroke) / 2;
  const circ = 2 * Math.PI * r;
  const dash = (Math.max(0, Math.min(100, score)) / 100) * circ;

  let color = 'var(--down)';
  if (grade === 'S') color = 'var(--up)';
  else if (grade === 'A') color = 'var(--gold)';
  else if (grade === 'B') color = 'var(--ink)';

  return `
    <svg width="${size}" height="${size}" viewBox="0 0 ${size} ${size}" role="img" aria-label="必勝總分 ${score} 分">
      <circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="var(--bg-subtle)" stroke-width="${stroke}" />
      <circle
        cx="${size / 2}"
        cy="${size / 2}"
        r="${r}"
        fill="none"
        stroke="${color}"
        stroke-width="${stroke}"
        stroke-linecap="round"
        stroke-dasharray="${dash.toFixed(1)} ${circ.toFixed(1)}"
        transform="rotate(-90 ${size / 2} ${size / 2})"
      />
      <text x="50%" y="48%" text-anchor="middle" dominant-baseline="central" fill="var(--ink)" font-family="var(--font-mono)" font-size="25" font-weight="700">${score}</text>
      <text x="50%" y="69%" text-anchor="middle" fill="var(--ink-muted)" font-family="var(--font-sans)" font-size="10">必勝總分</text>
    </svg>
  `;
}

/**
 * 六維飆股戰力雷達圖 (6-Axis SVG Radar)
 */
export function renderRadarSVG(axes = []) {
  const size = 250;
  const cx = size / 2;
  const cy = size / 2;
  const maxR = 82;
  const levels = [0.25, 0.5, 0.75, 1.0];
  const count = axes.length || 6;

  const angleFor = (idx) => (Math.PI * 2 * idx) / count - Math.PI / 2;

  const rings = levels.map((lvl) => {
    const pts = Array.from({ length: count }, (_, i) => {
      const a = angleFor(i);
      return `${(cx + Math.cos(a) * maxR * lvl).toFixed(1)},${(cy + Math.sin(a) * maxR * lvl).toFixed(1)}`;
    }).join(' ');
    return `<polygon points="${pts}" fill="none" stroke="var(--border)" stroke-width="1" />`;
  }).join('');

  const spokes = axes.map((axis, i) => {
    const a = angleFor(i);
    const x2 = cx + Math.cos(a) * maxR;
    const y2 = cy + Math.sin(a) * maxR;
    const lx = cx + Math.cos(a) * (maxR + 24);
    const ly = cy + Math.sin(a) * (maxR + 18);
    return `
      <line x1="${cx}" y1="${cy}" x2="${x2.toFixed(1)}" y2="${y2.toFixed(1)}" stroke="var(--border)" stroke-width="1" />
      <text x="${lx.toFixed(1)}" y="${ly.toFixed(1)}" text-anchor="middle" dominant-baseline="central" fill="var(--ink-secondary)" font-size="11" font-weight="600">${escapeSVG(axis.label)}</text>
    `;
  }).join('');

  const dataPts = axes.map((axis, i) => {
    const a = angleFor(i);
    const r = (Math.max(8, Math.min(100, axis.value)) / 100) * maxR;
    return `${(cx + Math.cos(a) * r).toFixed(1)},${(cy + Math.sin(a) * r).toFixed(1)}`;
  }).join(' ');

  const dots = axes.map((axis, i) => {
    const a = angleFor(i);
    const r = (Math.max(8, Math.min(100, axis.value)) / 100) * maxR;
    return `<circle cx="${(cx + Math.cos(a) * r).toFixed(1)}" cy="${(cy + Math.sin(a) * r).toFixed(1)}" r="3.4" fill="var(--up)" />`;
  }).join('');

  return `
    <svg width="${size}" height="${size}" viewBox="0 0 ${size} ${size}" role="img" aria-label="六維飆股戰力雷達圖">
      ${rings}
      ${spokes}
      <polygon points="${dataPts}" fill="var(--up-bg)" stroke="var(--up)" stroke-width="2" stroke-linejoin="round" />
      ${dots}
    </svg>
  `;
}

/**
 * 多策略淨值曲線對比圖 (V1 基準版 vs V5 終極狙擊版 vs 自訂沙盒)
 */
export function renderEquityCurveSVG(seriesList = [], oosSplitDay = 500) {
  if (!seriesList.length || !seriesList[0].data.length) return '';
  const w = 680;
  const h = 230;
  const padL = 44;
  const padR = 16;
  const padT = 16;
  const padB = 28;

  const allEquities = seriesList.flatMap((s) => s.data.map((p) => p.equity));
  const minY = Math.min(90, ...allEquities);
  const maxY = Math.max(115, ...allEquities);
  const rangeY = maxY - minY || 1;

  const days = seriesList[0].data.map((p) => p.day);
  const minX = days[0];
  const maxX = days[days.length - 1];
  const rangeX = maxX - minX || 1;

  const toX = (day) => padL + ((day - minX) / rangeX) * (w - padL - padR);
  const toY = (eq) => h - padB - ((eq - minY) / rangeY) * (h - padT - padB);

  // Horizontal grid lines
  const yTicks = 4;
  const gridLines = Array.from({ length: yTicks + 1 }, (_, i) => {
    const val = minY + (rangeY * i) / yTicks;
    const y = toY(val);
    return `
      <line x1="${padL}" y1="${y.toFixed(1)}" x2="${w - padR}" y2="${y.toFixed(1)}" stroke="var(--border)" stroke-dasharray="${i === 0 ? '' : '3 3'}" />
      <text x="${padL - 8}" y="${y.toFixed(1)}" text-anchor="end" dominant-baseline="central" fill="var(--ink-muted)" font-family="var(--font-mono)" font-size="10">${Math.round(val)}</text>
    `;
  }).join('');

  // In-Sample / Out-of-Sample vertical divider
  const splitX = toX(oosSplitDay);
  const splitMarker = oosSplitDay > minX && oosSplitDay < maxX
    ? `
      <line x1="${splitX.toFixed(1)}" y1="${padT}" x2="${splitX.toFixed(1)}" y2="${h - padB}" stroke="var(--gold)" stroke-width="1.2" stroke-dasharray="4 3" />
      <text x="${(splitX + 6).toFixed(1)}" y="${padT + 10}" fill="var(--gold)" font-size="10" font-weight="600">樣本外驗證區 (OOS) →</text>
    `
    : '';

  // Base 100 line
  const y100 = toY(100);
  const baseLine = `<line x1="${padL}" y1="${y100.toFixed(1)}" x2="${w - padR}" y2="${y100.toFixed(1)}" stroke="var(--border-strong)" stroke-width="1" />`;

  // Downsample points for crisp SVG rendering
  const polylines = seriesList.map((s) => {
    const step = Math.max(1, Math.floor(s.data.length / 180));
    const pts = [];
    for (let i = 0; i < s.data.length; i += step) {
      pts.push(`${toX(s.data[i].day).toFixed(1)},${toY(s.data[i].equity).toFixed(1)}`);
    }
    const last = s.data[s.data.length - 1];
    pts.push(`${toX(last.day).toFixed(1)},${toY(last.equity).toFixed(1)}`);
    return `<polyline points="${pts.join(' ')}" fill="none" stroke="${s.color}" stroke-width="${s.strokeWidth || 2}" stroke-dasharray="${s.dashed ? '5 3' : ''}" stroke-linecap="round" stroke-linejoin="round" />`;
  }).join('');

  return `
    <svg viewBox="0 0 ${w} ${h}" width="100%" height="${h}" role="img" aria-label="多策略淨值曲線對比圖">
      ${gridLines}
      ${baseLine}
      ${splitMarker}
      ${polylines}
      <text x="${padL}" y="${h - 8}" fill="var(--ink-muted)" font-family="var(--font-mono)" font-size="10">Day ${minX}</text>
      <text x="${w - padR}" y="${h - 8}" text-anchor="end" fill="var(--ink-muted)" font-family="var(--font-mono)" font-size="10">Day ${maxX} (淨值基準=100)</text>
    </svg>
  `;
}

/**
 * 資金輪動四象限 (RRG 概念) 氣泡散點圖
 * 橫軸：價量動能 (0-100) | 縱軸：法人資金流入 (0-100) | 氣泡大小：成交值佔比
 */
export function renderRotationQuadrantSVG(sectors = []) {
  if (!sectors.length) return '';
  const w = 680;
  const h = 360;
  const padL = 48;
  const padR = 24;
  const padT = 34;
  const padB = 34;

  const plotW = w - padL - padR;
  const plotH = h - padT - padB;
  const toX = (score) => padL + (Math.max(7, Math.min(93, score)) / 100) * plotW;
  const toY = (score) => padT + ((100 - Math.max(8, Math.min(90, score))) / 100) * plotH;

  const midX = toX(52);
  const midY = toY(52);

  const quadBg = `
    <rect x="${midX.toFixed(1)}" y="${padT}" width="${(w - padR - midX).toFixed(1)}" height="${(midY - padT).toFixed(1)}" fill="var(--up-bg)" opacity="0.55" />
    <rect x="${padL}" y="${padT}" width="${(midX - padL).toFixed(1)}" height="${(midY - padT).toFixed(1)}" fill="var(--gold-bg)" opacity="0.45" />
    <rect x="${padL}" y="${midY.toFixed(1)}" width="${(midX - padL).toFixed(1)}" height="${(h - padB - midY).toFixed(1)}" fill="var(--down-bg)" opacity="0.35" />
  `;

  const quadLabels = `
    <text x="${w - padR - 6}" y="${padT - 10}" text-anchor="end" fill="var(--up)" font-size="11" font-weight="700">↗ 領漲主升（主流強勢）</text>
    <text x="${padL + 4}" y="${padT - 10}" text-anchor="start" fill="var(--gold)" font-size="11" font-weight="700">↖ 資金切入（提早卡位）</text>
    <text x="${w - padR - 8}" y="${h - padB - 8}" text-anchor="end" fill="var(--ink-secondary)" font-size="10.5" font-weight="600">↘ 高檔調節</text>
    <text x="${padL + 8}" y="${h - padB - 8}" text-anchor="start" fill="var(--down)" font-size="10.5" font-weight="600">↙ 資金流出</text>
  `;

  const shortNames = {
    satellite: '低軌衛星',
    cyber: '資安憑證',
    semi: '半導體設備',
    aiserver: 'AI伺服器',
    thermal: 'AI散熱',
    pcb: 'CCL/載板',
    icdesign: 'IC設計',
    optics: '網通CPO',
    memory: '記憶體被動',
    power: '重電綠能',
    biotech: '生技隱眼',
    shipping: '航運航空',
    finance: '金融壽險',
    trad: '塑化鋼鐵'
  };

  const colorMap = {
    leading: 'var(--up)',
    improving: 'var(--gold)',
    weakening: 'var(--ink-secondary)',
    lagging: 'var(--down)'
  };

  const placedLabels = [];
  const bubbles = sectors.map((sec) => {
    const cx = toX(sec.momentumScore);
    const cy = toY(sec.flowScore);
    const r = Math.max(7, Math.min(18, 6 + Math.sqrt(sec.volumeSharePct || 1) * 2.8));
    const fill = colorMap[sec.quadrant] || 'var(--ink)';
    const label = shortNames[sec.id] || sec.name.slice(0, 5);

    // 簡易標籤防重疊：預設放氣泡上方，若與已放置標籤衝突則改放下方或微調
    let ly = cy - r - 6;
    if (ly < padT + 14) ly = cy + r + 13;
    for (let attempt = 0; attempt < 4; attempt++) {
      const collides = placedLabels.some((p) => Math.abs(p.x - cx) < 56 && Math.abs(p.y - ly) < 15);
      if (!collides) break;
      ly = attempt === 0 ? cy + r + 13 : ly + 14;
    }
    placedLabels.push({ x: cx, y: ly });

    return `
      <g class="rrg-node">
        <circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${r.toFixed(1)}" fill="${fill}" fill-opacity="0.22" stroke="${fill}" stroke-width="2" />
        <circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="2.8" fill="${fill}" />
        <text x="${cx.toFixed(1)}" y="${ly.toFixed(1)}" text-anchor="middle" fill="var(--ink)" font-size="10.5" font-weight="600">${escapeSVG(label)}</text>
      </g>
    `;
  }).join('');

  return `
    <svg viewBox="0 0 ${w} ${h}" width="100%" height="${h}" role="img" aria-label="台股12大族群資金輪動四象限圖">
      ${quadBg}
      <rect x="${padL}" y="${padT}" width="${plotW}" height="${plotH}" fill="none" stroke="var(--border-strong)" stroke-width="1" />
      <line x1="${midX.toFixed(1)}" y1="${padT}" x2="${midX.toFixed(1)}" y2="${h - padB}" stroke="var(--border-strong)" stroke-dasharray="4 3" />
      <line x1="${padL}" y1="${midY.toFixed(1)}" x2="${w - padR}" y2="${midY.toFixed(1)}" stroke="var(--border-strong)" stroke-dasharray="4 3" />
      ${quadLabels}
      ${bubbles}
      <text x="${padL + plotW / 2}" y="${h - 8}" text-anchor="middle" fill="var(--ink-muted)" font-size="10.5">價量動能與相對強度 →</text>
      <text x="14" y="${padT + plotH / 2}" text-anchor="middle" fill="var(--ink-muted)" font-size="10.5" transform="rotate(-90 14 ${padT + plotH / 2})">法人資金流入動能 →</text>
    </svg>
  `;
}
