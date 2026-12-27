#!/usr/bin/env python3
"""
台股飆股必勝方程式 — 盤中快報 / 盤後日報 自動手機推播腳本
支援（可同時或擇一啟用，未設定 Secret 自動安靜略過）：
1. LINE Messaging API Push（純主動推播 /v2/bot/message/push，完全不影響原本 LINE Bot 的 Webhook 網頁）
   - Secrets: LINE_CHANNEL_ACCESS_TOKEN, LINE_USER_ID
2. Telegram Bot
   - Secrets: TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
3. Discord Webhook
   - Secrets: DISCORD_WEBHOOK_URL
"""

import argparse
import json
import os
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

TZ_TW = timezone(timedelta(hours=8))
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PICKS_PATH = os.path.join(ROOT_DIR, "data", "daily_picks.json")
HISTORY_PATH = os.path.join(ROOT_DIR, "data", "signal_history.json")
PWA_URL = "https://erica0911.github.io/tw-superstock-pwa/"


def post_json(url: str, payload: dict, headers: dict = None):
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req_headers = {"Content-Type": "application/json", "User-Agent": "TW-Superstock-PWA/1.6"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, data=body, headers=req_headers, method="POST")
    with urllib.request.urlopen(req, timeout=12) as resp:
        return resp.status


def build_track_lines(history: dict, limit: int = 5) -> str:
    if not history or not history.get("signals"):
        return "• 尚無歷史推薦追蹤紀錄"
    lines = []
    for s in history["signals"][:limit]:
        ret = float(s.get("returnPct", 0))
        today_chg = s.get("todayChangePct")
        today_str = f"｜今日{today_chg:+.1f}%" if today_chg is not None else ""
        icon = "🔥" if ret >= 9 else "🔴" if ret > 0 else "🟢" if ret < 0 else "⚪"
        lines.append(
            f"{icon} {s['code']} {s['name']}｜{s['entryPrice']}→{s['currentPrice']} ({ret:+.1f}%{today_str})"
        )
    return "\n".join(lines)


def format_entry_hint(pick: dict, stock_map: dict) -> str:
    st = stock_map.get(pick.get("code"), {})
    ep = pick.get("entryPlan") or st.get("entryPlan") or {}
    if not ep or not ep.get("entryLow") or not ep.get("stopLossPrice"):
        return ""
    extras = []
    rs_val = pick.get("rsRating") or st.get("rsRating")
    if rs_val:
        extras.append(f"RS {rs_val}")
    tcr = pick.get("trustCapitalRatio5d")
    if tcr is None:
        tcr = st.get("trustCapitalRatio5d")
    if tcr and tcr >= 0.12:
        extras.append(f"投本比 {tcr:.2f}%")
    if ep.get("trustCost10d"):
        extras.append(f"投信成本 {ep['trustCost10d']}")
    extra_txt = f"｜{'・'.join(extras)}" if extras else ""
    return (
        f"\n  ↳ {ep.get('statusLabel', '買點評估')}｜"
        f"買區 {ep['entryLow']}~{ep['entryHigh']}｜上限 {ep['maxChasePrice']}｜停損 {ep['stopLossPrice']}{extra_txt}"
    )


def _format_pick_tags(p: dict) -> str:
    tags = []
    if p.get("vcpSignal"):
        tags.append("⚡VCP收縮")
    if p.get("pullbackSignal"):
        tags.append("黃金回測")
    if p.get("revAccelerating"):
        tags.append("營收加速")
    if p.get("newHigh60d"):
        tags.append("創60日新高")
    return "".join(f"【{t}】" for t in tags[:2])


def build_daily_message(data: dict, history: dict = None) -> str:
    updated = data.get("updatedAt", "")
    mkt = data.get("market", {})
    lamp = "🔴 多頭安全" if mkt.get("bullish", True) else "🟢 空頭警戒"
    mkt_text = mkt.get("statusText", "")
    stock_map = {s["code"]: s for s in data.get("stocks", []) if s.get("code")}

    sectors = data.get("sectorRotation", [])
    hot_secs = [s for s in sectors if s.get("quadrant") in ("leading", "improving")][:3]
    sec_lines = "\n".join(
        f"• [{s['quadrantLabel']}] {s['name']}（佔比 {s['volumeSharePct']}%，領頭：{s['leaderCode']} {s['leaderName']}）"
        for s in hot_secs
    ) or "• 暫無強勢流入族群"

    picks = data.get("v5TopPicks", [])[:3]
    pick_lines = "\n".join(
        f"• {p['code']} {p['name']}｜{p['price']}元 ({p['changePct']:+.1f}%)｜{p['score']}分"
        + _format_pick_tags(p)
        + format_entry_hint(p, stock_map)
        for p in picks
    ) or "• 今日無符合防追高門檻標的"

    track_lines = build_track_lines(history, limit=4)

    dh = data.get("dynamicDarkHorses", [])[:2]
    dh_lines = "\n".join(
        f"• {d['code']} {d['name']} ({d['price']}元)：{d.get('reason', '')}"
        for d in dh
    ) or "• 今日無新增動態黑馬"

    pod_data = data.get("podcastTrends", {})
    pod = pod_data.get("hotTopics", [])[:3]
    pod_str = "、".join(
        f"{t['topic']}({t.get('stanceLabel', '追蹤')})" for t in pod
    ) if pod else "無更新"
    pod_picks = pod_data.get("synthesizedPicks", [])[:3]
    pod_pick_lines = "\n".join(
        f"• {p['code']} {p['name']} ({p['price']}元 {p['changePct']:+.1f}%)｜{p.get('verdict', '')}"
        for p in pod_picks
    )
    pod_pick_block = f"\n🎯 Podcast 趨勢驗證標的：\n{pod_pick_lines}\n" if pod_pick_lines else ""

    return (
        f"📈 台股飆股必勝方程式 V6｜盤後日報\n"
        f"時間：{updated}\n"
        f"大盤濾網：{lamp}\n"
        f"{mkt_text}\n\n"
        f"📊 歷次推薦標的表現追蹤：\n{track_lines}\n\n"
        f"🎯 今日 V6 嚴選買點標的（防追高×RS×投本比）：\n{pick_lines}\n\n"
        f"🔥 資金輪動強勢前 3 族群：\n{sec_lines}\n\n"
        f"🐎 全市場動態黑馬：\n{dh_lines}\n\n"
        f"🎙️ 財經 Podcast 內化趨勢：{pod_str}\n"
        f"{pod_pick_block}"
        f"👉 完整明細：{PWA_URL}"
    )


def build_intraday_message(data: dict, history: dict = None) -> str:
    intra = data.get("intraday", {})
    session = intra.get("sessionLabel", "盤中即時快報")
    updated = intra.get("updatedAt") or data.get("updatedAt", "")
    mkt = data.get("market", {})
    lamp = "🔴 多頭" if mkt.get("bullish", True) else "🟢 警戒"
    mkt_text = mkt.get("statusText", "")
    stock_map = {s["code"]: s for s in data.get("stocks", []) if s.get("code")}

    track_lines = build_track_lines(history, limit=5)

    picks = data.get("v5TopPicks", [])[:3]
    pick_lines = "\n".join(
        f"• {p['code']} {p['name']}｜{p['price']}元 ({p['changePct']:+.1f}%)｜{p['score']}分"
        + _format_pick_tags(p)
        + format_entry_hint(p, stock_map)
        for p in picks
    ) or "• 暫無符合標的"

    alerts = []
    for p in picks:
        ep = p.get("entryPlan") or stock_map.get(p.get("code"), {}).get("entryPlan") or {}
        if ep.get("status") in ("in_zone", "breakout"):
            tag = "⚡VCP買區" if ep.get("strategyType") == "vcp" else "進入買區"
            alerts.append(f"🟢 {p['code']} {p['name']} 現價 {p['price']} 元{tag} ({ep['entryLow']}~{ep['entryHigh']})")
    if history:
        for s in history.get("signals", [])[:10]:
            ret = float(s.get("returnPct", 0))
            if ret >= 9.0:
                alerts.append(f"💰 {s['code']} {s['name']} 累積 {ret:+.1f}%（達 +9% 分批鎖利區）")
            elif s.get("status") == "觸及移動停利保護":
                alerts.append(f"🛡️ {s['code']} {s['name']} 觸及移動停利防線 ({s.get('trailingStopPrice')} 元)")
            elif ret <= -7.5 or s.get("status") == "觸及停損防線":
                alerts.append(f"⚠️ {s['code']} {s['name']} 累積 {ret:+.1f}%（觸及結構停損防線）")
    alert_block = f"\n🚨 盤中買點／紀律觸發提醒：\n" + "\n".join(alerts[:5]) + "\n" if alerts else ""

    return (
        f"⚡ 台股飆股方程式 V6｜{session}\n"
        f"時間：{updated}\n"
        f"大盤：{lamp}｜{mkt_text}\n"
        f"{alert_block}\n"
        f"📊 歷次推薦標的即時表現：\n{track_lines}\n\n"
        f"🎯 今日 V6 精選即時報價：\n{pick_lines}\n\n"
        f"👉 打開 PWA 即時看板：{PWA_URL}"
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["daily", "intraday"], default="daily")
    parser.add_argument("--force", action="store_true", help="忽略週末／休市日檢查強制推播")
    args = parser.parse_args()

    now_tw = datetime.now(TZ_TW)
    if not args.force and now_tw.weekday() >= 5:
        print(f"[SKIP] 今日 ({now_tw.strftime('%Y-%m-%d')}) 為週末台股休市，略過 {args.mode} 推播以節省額度。")
        return

    if not os.path.exists(PICKS_PATH):
        print("[SKIP] daily_picks.json not found.")
        return
    with open(PICKS_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)

    # 國定假日防呆：盤中模式若 TWSE MIS 回傳的交易日期完全不含今日（表示今日為國定假日休市），自動略過推播
    if not args.force and args.mode == "intraday":
        today_ymd = now_tw.strftime("%Y%m%d")
        trade_dates = [str(d).strip() for d in (data.get("intraday", {}).get("tradeDates") or []) if d]
        if trade_dates and today_ymd not in trade_dates:
            print(f"[SKIP] 證交所最新交易日為 {','.join(trade_dates)}（非今日 {today_ymd}，研判為國定假日休市），略過盤中推播。")
            return

    history = None
    if os.path.exists(HISTORY_PATH):
        try:
            with open(HISTORY_PATH, "r", encoding="utf-8") as f:
                history = json.load(f)
        except Exception:
            history = None

    msg = build_intraday_message(data, history) if args.mode == "intraday" else build_daily_message(data, history)
    sent_any = False

    # 1. LINE Messaging API Push (不干擾既有 Webhook)
    line_token = os.environ.get("LINE_CHANNEL_ACCESS_TOKEN", "").strip()
    line_user = os.environ.get("LINE_USER_ID", "").strip()
    if line_token and line_user:
        try:
            st = post_json(
                "https://api.line.me/v2/bot/message/push",
                {"to": line_user, "messages": [{"type": "text", "text": msg[:4800]}]},
                headers={"Authorization": f"Bearer {line_token}"},
            )
            print(f"✓ LINE Bot 主動推播成功 [{args.mode}] (HTTP {st})")
            sent_any = True
        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8", errors="replace")
            print(f"[WARN] LINE push failed (HTTP {e.code}): {err_body}")
        except Exception as e:
            print(f"[WARN] LINE push failed: {e}")

    # 2. Telegram Bot
    tg_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    tg_chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if tg_token and tg_chat:
        try:
            st = post_json(
                f"https://api.telegram.org/bot{tg_token}/sendMessage",
                {"chat_id": tg_chat, "text": msg, "disable_web_page_preview": True},
            )
            print(f"✓ Telegram 推播成功 [{args.mode}] (HTTP {st})")
            sent_any = True
        except Exception as e:
            print(f"[WARN] Telegram push failed: {e}")

    # 3. Discord Webhook
    discord_url = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()
    if discord_url:
        try:
            st = post_json(discord_url, {"content": msg[:1900]})
            print(f"✓ Discord 推播成功 [{args.mode}] (HTTP {st})")
            sent_any = True
        except Exception as e:
            print(f"[WARN] Discord push failed: {e}")

    if not sent_any:
        print("[INFO] 未設定任何推播 Secret（LINE / Telegram / Discord），略過推播。")


if __name__ == "__main__":
    main()
