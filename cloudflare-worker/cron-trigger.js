/**
 * 台股飆股必勝方程式 — Cloudflare Worker 準點排程觸發器（完全免費、精準到分鐘）
 *
 * 為什麼需要這支？
 * GitHub Actions 內建的免費 cron (schedule) 常延遲 2～9 小時；
 * 改用 Cloudflare Workers Cron Trigger 準點呼叫 GitHub Actions workflow_dispatch API，
 * 就能在每個交易日精準於 09:30、11:30、13:10、16:30（台灣時間）準時抓報價並推播 LINE！
 *
 * 部署步驟（只需 3 分鐘）：
 * 1. 到 GitHub → Settings → Developer settings → Fine-grained tokens → Generate new token
 *    - Repository access：只勾選 tw-superstock-pwa
 *    - Permissions → Repository permissions → Actions：設為 Read and write
 *    - 複製產生的 Token
 * 2. 登入 https://dash.cloudflare.com → Workers & Pages → Create Worker
 *    - 命名例如 tw-superstock-cron，將本檔案完整貼上並按 Deploy
 * 3. 在該 Worker 的 Settings → Variables and Secrets 新增 Secret：
 *    - Name: GITHUB_TOKEN  （貼上步驟 1 的 Fine-grained token）
 * 4. 在該 Worker 的 Settings → Trigger Events → Cron Triggers 新增以下 4 組 UTC 時間（週一至週五）：
 *    - 30 1 * * MON-FRI   (台灣時間 09:30 早盤快報)
 *    - 30 3 * * MON-FRI   (台灣時間 11:30 午盤追蹤)
 *    - 10 5 * * MON-FRI   (台灣時間 13:10 尾盤確認)
 *    - 30 8 * * MON-FRI   (台灣時間 16:30 盤後日報 + Podcast AI 內化)
 */

const REPO = 'erica0911/tw-superstock-pwa';
const REF = 'init-pwa';

const CRON_TO_WORKFLOW = {
  '30 1 * * MON-FRI': 'intraday-update.yml',
  '30 3 * * MON-FRI': 'intraday-update.yml',
  '10 5 * * MON-FRI': 'intraday-update.yml',
  '30 8 * * MON-FRI': 'daily-update.yml',
};

function resolveWorkflow(cronExpr = '') {
  if (CRON_TO_WORKFLOW[cronExpr]) return CRON_TO_WORKFLOW[cronExpr];
  const parts = cronExpr.trim().split(/\s+/);
  const hm = parts.slice(0, 2).join(' ');
  if (hm === '30 8') return 'daily-update.yml';
  return 'intraday-update.yml';
}

async function triggerWorkflow(workflowFile, token) {
  const url = `https://api.github.com/repos/${REPO}/actions/workflows/${workflowFile}/dispatches`;
  const resp = await fetch(url, {
    method: 'POST',
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: 'application/vnd.github+json',
      'X-GitHub-Api-Version': '2022-11-28',
      'User-Agent': 'tw-superstock-cron-worker',
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({ ref: REF }),
  });
  return { ok: resp.ok, status: resp.status, workflowFile };
}

export default {
  async scheduled(event, env, ctx) {
    // 防呆：以台灣時間 (UTC+8) 檢查是否為週六／週日，休市日一律略過不觸發
    const twNow = new Date(Date.now() + 8 * 60 * 60 * 1000);
    const twDay = twNow.getUTCDay(); // 0 = 週日, 6 = 週六
    if (twDay === 0 || twDay === 6) {
      console.log(`Skipped weekend trigger (Taiwan day=${twDay}, cron=${event.cron})`);
      return;
    }
    if (!env.GITHUB_TOKEN) {
      console.error('Missing GITHUB_TOKEN secret');
      return;
    }
    const workflowFile = resolveWorkflow(event.cron);
    const result = await triggerWorkflow(workflowFile, env.GITHUB_TOKEN);
    console.log('Triggered workflow:', JSON.stringify(result));
  },

  async fetch(request) {
    return new Response(
      JSON.stringify({
        ok: true,
        service: 'tw-superstock-cron-trigger',
        schedules: Object.entries(CRON_TO_WORKFLOW).map(([cron, workflow]) => ({ cron, workflow })),
      }),
      { headers: { 'Content-Type': 'application/json; charset=utf-8' } }
    );
  },
};
