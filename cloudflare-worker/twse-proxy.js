/**
 * 台股飆股必勝方程式 PWA — 免費盤中即時報價代理 (Cloudflare Workers)
 *
 * 部署方式（完全免費，每日 100,000 次請求額度）：
 * 1. 前往 https://dash.cloudflare.com → Workers & Pages → Create Worker
 * 2. 將本檔案全部程式碼貼上並按 Deploy
 * 3. 複製產生的網址（例如 https://twse-proxy.你的帳號.workers.dev）
 * 4. 貼到 PWA 網頁上方的「⚙️ 即時報價代理」設定欄，之後按「🔄 即時刷新」即可秒抓證交所 TWSE MIS 盤中即時報價！
 */

const ALLOWED_ORIGINS = new Set([
  'https://erica0911.github.io'
]);

export default {
  async fetch(request) {
    const origin = request.headers.get('Origin') || '';
    const isAllowedOrigin = !origin || ALLOWED_ORIGINS.has(origin);
    const corsHeaders = {
      'Access-Control-Allow-Origin': ALLOWED_ORIGINS.has(origin) ? origin : 'https://erica0911.github.io',
      'Access-Control-Allow-Methods': 'GET, OPTIONS',
      'Access-Control-Allow-Headers': 'Content-Type',
      'Vary': 'Origin',
      'Content-Type': 'application/json; charset=utf-8',
      'Cache-Control': 'no-store'
    };

    if (!isAllowedOrigin) {
      return new Response(
        JSON.stringify({ ok: false, error: 'Origin not allowed.' }),
        { status: 403, headers: corsHeaders }
      );
    }

    if (request.method === 'OPTIONS') {
      return new Response(null, { status: 204, headers: corsHeaders });
    }

    const url = new URL(request.url);
    const exCh = (url.searchParams.get('ex_ch') || '').trim();
    if (!exCh) {
      return new Response(
        JSON.stringify({ ok: true, message: 'TWSE MIS Intraday Proxy Ready. Pass ?ex_ch=tse_2330.tw|tse_t00.tw' }),
        { status: 200, headers: corsHeaders }
      );
    }

    // 僅允許合法的 tse_ / otc_ 代號查詢，避免被濫用為開放代理
    const tokens = exCh.split('|').filter((t) => /^(tse|otc)_[0-9A-Za-z]{2,8}\.tw$/.test(t));
    if (tokens.length === 0 || tokens.length > 40) {
      return new Response(
        JSON.stringify({ ok: false, error: 'Invalid or too many ex_ch symbols (max 40).' }),
        { status: 400, headers: corsHeaders }
      );
    }

    const targetUrl = `https://mis.twse.com.tw/stock/api/getStockInfo.jsp?ex_ch=${encodeURIComponent(tokens.join('|'))}&json=1&delay=0`;
    try {
      const upstream = await fetch(targetUrl, {
        headers: {
          'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0.0.0 Safari/537.36',
          'Referer': 'https://mis.twse.com.tw/stock/fibest.jsp',
          'Accept': 'application/json'
        }
      });
      const body = await upstream.text();
      return new Response(body, { status: upstream.status, headers: corsHeaders });
    } catch (err) {
      return new Response(
        JSON.stringify({ ok: false, error: String(err) }),
        { status: 502, headers: corsHeaders }
      );
    }
  }
};
