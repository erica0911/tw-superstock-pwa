/**
 * 純 SVG 金融視覺化圖表模組（零外部套件依賴、100% 離線渲染）
 */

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
      <text x="${lx.toFixed(1)}" y="${ly.toFixed(1)}" text-anchor="middle" dominant-baseline="central" fill="var(--ink-secondary)" font-size="11" font-weight="600">${axis.label}</text>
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
