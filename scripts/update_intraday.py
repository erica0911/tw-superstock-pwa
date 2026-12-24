#!/usr/bin/env python3
"""
台股飆股必勝方程式 — 盤中即時行情更新腳本 (TWSE MIS 官方即時介面 + Yahoo 備援)
- 抓取大盤加權指數 (tse_t00.tw) 與全追蹤名單 + 歷史推薦標的即時報價
- 計算盤中即時漲跌幅、預估全天成交量，即時更新 data/daily_picks.json 與 data/signal_history.json
"""

import json
import os
import ssl
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from entry_plan import build_entry_plan

TW_TZ = timezone(timedelta(hours=8))
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PICKS_PATH = os.path.join(ROOT_DIR, "data", "daily_picks.json")
HISTORY_PATH = os.path.join(ROOT_DIR, "data", "signal_history.json")

SSL_CTX = ssl.create_default_context()
SSL_CTX.check_hostname = False
SSL_CTX.verify_mode = ssl.CERT_NONE

HEADERS_MIS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0.0.0 Safari/537.36",
    "Referer": "https://mis.twse.com.tw/stock/fibest.jsp",
    "Accept": "application/json, text/javascript, */*; q=0.01",
}

HEADERS_YF = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126.0.0.0 Safari/537.36",
    "Accept": "application/json",
}


def safe_float(val, default=0.0):
    if val is None:
        return default
    s = str(val).replace(",", "").strip()
    if not s or s in ("-", "--", "N/A"):
        return default
    try:
        return float(s)
    except ValueError:
        return default


import http.cookiejar

_MIS_OPENER = None


def _get_mis_opener():
    """初始化 TWSE MIS Session Cookie（部分時段或雲端 IP 無 Cookie 時會只回昨收或空值）"""
    global _MIS_OPENER
    if _MIS_OPENER is not None:
        return _MIS_OPENER
    cj = http.cookiejar.CookieJar()
    handler = urllib.request.HTTPSHandler(context=SSL_CTX)
    opener = urllib.request.build_opener(handler, urllib.request.HTTPCookieProcessor(cj))
    try:
        req = urllib.request.Request(
            "https://mis.twse.com.tw/stock/fibest.jsp",
            headers={"User-Agent": HEADERS_MIS["User-Agent"]},
        )
        with opener.open(req, timeout=8):
            pass
    except Exception:
        pass
    _MIS_OPENER = opener
    return opener


def parse_mis_price(item: dict):
    """
    解析 TWSE MIS 單筆即時報價，回傳 (price, y_close, is_live_tick)。
    is_live_tick=True 代表價格來自真實成交價 z 或委買/委賣五檔，而非單純退回昨收 y。
    """
    z = safe_float(item.get("z"), 0.0)
    y_close = safe_float(item.get("y"), 0.0)
    if z > 0:
        return z, y_close, True

    bids = [safe_float(x) for x in str(item.get("b", "")).split("_") if safe_float(x) > 0]
    asks = [safe_float(x) for x in str(item.get("a", "")).split("_") if safe_float(x) > 0]
    if bids:
        return bids[0], y_close, True
    if asks:
        return asks[0], y_close, True

    if y_close > 0:
        return y_close, y_close, False
    return 0.0, 0.0, False


def fetch_mis_batch(ex_ch_items: list) -> dict:
    """呼叫 TWSE MIS 批次即時報價 API（帶 Session Cookie 與即時成交驗證）"""
    if not ex_ch_items:
        return {}
    query = "|".join(ex_ch_items)
    ts_ms = int(time.time() * 1000)
    url = f"https://mis.twse.com.tw/stock/api/getStockInfo.jsp?ex_ch={query}&json=1&delay=0&_={ts_ms}"
    req = urllib.request.Request(url, headers=HEADERS_MIS)
    opener = _get_mis_opener()
    with opener.open(req, timeout=12) as resp:
        data = json.loads(resp.read().decode("utf-8", errors="ignore"))
    result = {}
    for item in data.get("msgArray", []):
        code = str(item.get("c", "")).strip()
        if not code:
            continue
        price, y_close, is_live = parse_mis_price(item)
        if price <= 0:
            continue
        chg_pct = round(((price - y_close) / y_close) * 100.0, 2) if y_close > 0 else 0.0
        result[code] = {
            "price": round(price, 2),
            "prevClose": round(y_close, 2),
            "changePct": chg_pct,
            "high": round(safe_float(item.get("h"), price), 2),
            "low": round(safe_float(item.get("l"), price), 2),
            "volumeLots": int(safe_float(item.get("v"), 0)),
            "date": str(item.get("d", "")).strip(),
            "time": str(item.get("t", "")).strip(),
            "isLiveTick": is_live,
            "source": "TWSE_MIS",
        }
    return result


def fetch_yahoo_intraday(code: str, market: str = "TW"):
    """Yahoo Finance 盤中單檔備援"""
    suffix = ".TWO" if market == "TWO" else ".TW"
    symbol = "^TWII" if code == "t00" else f"{code}{suffix}"
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range=1d&interval=5m"
    try:
        req = urllib.request.Request(url, headers=HEADERS_YF)
        with urllib.request.urlopen(req, timeout=8) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        meta = payload["chart"]["result"][0]["meta"]
        price = safe_float(meta.get("regularMarketPrice"), 0.0)
        prev = safe_float(meta.get("chartPreviousClose") or meta.get("previousClose"), 0.0)
        if price <= 0:
            return None
        chg_pct = round(((price - prev) / prev) * 100.0, 2) if prev > 0 else 0.0
        vol_shares = safe_float(meta.get("regularMarketVolume"), 0.0)
        return {
            "price": round(price, 2),
            "prevClose": round(prev, 2),
            "changePct": chg_pct,
            "high": round(safe_float(meta.get("regularMarketDayHigh"), price), 2),
            "low": round(safe_float(meta.get("regularMarketDayLow"), price), 2),
            "volumeLots": int(vol_shares / 1000.0),
            "time": "",
            "source": "Yahoo",
        }
    except Exception:
        return None


def get_session_info(now_tw: datetime):
    mins = now_tw.hour * 60 + now_tw.minute
    open_m, close_m = 9 * 60, 13 * 60 + 30
    is_open = (now_tw.weekday() < 5) and (open_m <= mins <= close_m)
    if mins < open_m:
        label = "開盤前準備"
        elapsed = 270
    elif mins <= 10 * 60 + 30:
        label = "早盤即時掃描"
        elapsed = max(5, mins - open_m)
    elif mins <= 12 * 60 + 30:
        label = "午盤輪動追蹤"
        elapsed = max(5, mins - open_m)
    elif mins <= close_m:
        label = "尾盤確認快報"
        elapsed = max(5, mins - open_m)
    else:
        label = "盤後即時快照"
        elapsed = 270
    return label, is_open, elapsed


def main():
    if not os.path.exists(PICKS_PATH):
        print("[SKIP] data/daily_picks.json 不存在，請先執行盤後更新。")
        return

    with open(PICKS_PATH, "r", encoding="utf-8") as f:
        picks_data = json.load(f)

    history_data = None
    if os.path.exists(HISTORY_PATH):
        with open(HISTORY_PATH, "r", encoding="utf-8") as f:
            history_data = json.load(f)

    now_tw = datetime.now(TW_TZ)
    today_str = now_tw.strftime("%Y-%m-%d")
    ts_str = now_tw.strftime("%Y-%m-%d %H:%M TST")
    session_label, is_open, elapsed_mins = get_session_info(now_tw)
    vol_proj_factor = round(270.0 / max(5, elapsed_mins), 2)

    print(f"[{ts_str}] 啟動盤中即時更新（{session_label}，已開盤 {elapsed_mins}/270 分鐘，預估量倍率 {vol_proj_factor}x）")

    # 1. 收集所有需要抓取即時報價的代號與市場別
    code_market = {}
    for s in picks_data.get("stocks", []):
        code_market[s["code"]] = s.get("market", "TW")
    for p in picks_data.get("v5TopPicks", []):
        code_market.setdefault(p["code"], "TW")
    if history_data:
        for sig in history_data.get("signals", []):
            code_market.setdefault(sig["code"], "TW")

    ex_ch_list = ["tse_t00.tw"]
    for code, mkt in code_market.items():
        prefix = "otc" if mkt == "TWO" else "tse"
        ex_ch_list.append(f"{prefix}_{code}.tw")

    # 2. 分批抓取 TWSE MIS 即時行情（每批 12 檔 + 間隔 1.2 秒避免觸發限流漏抓）
    quotes = {}
    batch_size = 12
    for i in range(0, len(ex_ch_list), batch_size):
        batch = ex_ch_list[i : i + batch_size]
        for attempt in range(2):
            try:
                q = fetch_mis_batch(batch)
                if q:
                    quotes.update(q)
                    break
            except Exception as e:
                print(f"  [WARN] TWSE MIS 批次 {i // batch_size + 1} (第{attempt + 1}次) 失敗：{e}")
            time.sleep(1.5)
        time.sleep(1.2)

    # 針對 MIS 未回傳的標的，補抓一次（先原市場再試另一市場）
    missing_codes = [c for c in code_market if c not in quotes]
    if missing_codes:
        retry_same = [f"{'otc' if code_market[c] == 'TWO' else 'tse'}_{c}.tw" for c in missing_codes]
        for i in range(0, len(retry_same), 10):
            try:
                quotes.update(fetch_mis_batch(retry_same[i : i + 10]))
            except Exception:
                pass
            time.sleep(1.2)

    missing_otc = [f"otc_{c}.tw" for c, m in code_market.items() if c not in quotes and m == "TW"]
    if missing_otc:
        for i in range(0, len(missing_otc), 10):
            try:
                quotes.update(fetch_mis_batch(missing_otc[i : i + 10]))
            except Exception:
                pass
            time.sleep(1.0)

    for code, mkt in code_market.items():
        if code not in quotes:
            yf_q = fetch_yahoo_intraday(code, mkt)
            if yf_q:
                quotes[code] = yf_q

    if "t00" not in quotes:
        yf_idx = fetch_yahoo_intraday("t00", "TW")
        if yf_idx:
            quotes["t00"] = yf_idx

    live_count = sum(1 for q in quotes.values() if q.get("isLiveTick"))
    sample_dates = sorted({q.get("date", "") for q in quotes.values() if q.get("date")})
    missing_final = [c for c in code_market if c not in quotes]
    print(f"  ✓ 共取得 {len(quotes)}/{len(ex_ch_list)} 筆報價（含即時成交/五檔 {live_count} 筆，資料日期：{','.join(sample_dates) or '未知'}）")
    if missing_final:
        print(f"  [WARN] 仍漏抓 {len(missing_final)} 檔：{','.join(missing_final[:15])}")
    if not quotes:
        print("[WARN] 無法取得任何即時報價，保留現有資料。")
        return

    # 3. 更新大盤即時狀態
    if "t00" in quotes:
        q_idx = quotes["t00"]
        mkt_info = picks_data.get("market", {})
        ma20_idx = safe_float(mkt_info.get("ma20"), 0.0)
        ma60_idx = safe_float(mkt_info.get("ma60"), 0.0)
        bullish = q_idx["price"] >= ma20_idx if ma20_idx > 0 else mkt_info.get("bullish", True)
        mkt_info["close"] = q_idx["price"]
        mkt_info["changePct"] = q_idx["changePct"]
        mkt_info["bullish"] = bullish
        exp_pct = 80 if bullish else 25
        exp_lbl = "多頭安全（建議總倉位 ≤ 80%）" if bullish else "空頭警戒（總倉位降載 ≤ 25%・僅低接買區）"
        mkt_info["suggestedExposurePct"] = exp_pct
        mkt_info["exposureLabel"] = exp_lbl
        sign = "+" if q_idx["changePct"] >= 0 else ""
        ma_parts = []
        if ma20_idx > 0:
            ma_parts.append(f"20MA {ma20_idx:,.0f}")
        if ma60_idx > 0:
            ma_parts.append(f"60MA {ma60_idx:,.0f}")
        ma_str = f"｜{'｜'.join(ma_parts)}" if ma_parts else ""
        mkt_info["statusText"] = f"加權指數 {q_idx['price']:,.1f} ({sign}{q_idx['changePct']:.2f}%){ma_str}｜{exp_lbl}"
        picks_data["market"] = mkt_info

    # 4. 更新個股清單即時價格與盤中量能
    for s in picks_data.get("stocks", []):
        q = quotes.get(s["code"])
        if not q:
            continue
        s["price"] = q["price"]
        s["changePct"] = q["changePct"]
        s["intradayHigh"] = q["high"]
        s["intradayLow"] = q["low"]
        s["intradayVolumeLots"] = q["volumeLots"]
        s["intradayTime"] = q["time"] or now_tw.strftime("%H:%M")
        # 盤中預估全天成交量（張）
        if is_open and q["volumeLots"] > 0:
            s["estFullDayLots"] = int(q["volumeLots"] * vol_proj_factor)
        # 動態更新偏離20MA與即時走勢最後一點
        ma20 = safe_float(s.get("ma20"), 0.0)
        if ma20 > 0:
            s["bias20"] = round(((q["price"] - ma20) / ma20) * 100.0, 2)
        hist = s.get("history", [])
        if isinstance(hist, list) and len(hist) >= 2:
            hist[-1] = q["price"]
        s["entryPlan"] = build_entry_plan(s)

    plan_by_code = {s["code"]: s.get("entryPlan", {}) for s in picks_data.get("stocks", [])}

    # 5. 更新 v5TopPicks 即時價與進場燈號
    for p in picks_data.get("v5TopPicks", []):
        q = quotes.get(p["code"])
        if q:
            p["price"] = q["price"]
            p["changePct"] = q["changePct"]
        if p["code"] in plan_by_code:
            p["entryPlan"] = plan_by_code[p["code"]]

    # 6. 更新 dynamicDarkHorses 即時價與進場燈號
    for d in picks_data.get("dynamicDarkHorses", []):
        q = quotes.get(d["code"])
        if q:
            d["price"] = q["price"]
            d["changePct"] = q["changePct"]
        if d["code"] in plan_by_code:
            d["entryPlan"] = plan_by_code[d["code"]]

    picks_data["updatedAt"] = f"{ts_str} ({session_label})"
    picks_data["intraday"] = {
        "updatedAt": ts_str,
        "sessionLabel": session_label,
        "isMarketOpen": is_open,
        "elapsedMinutes": elapsed_mins,
        "volProjFactor": vol_proj_factor,
        "liveTickCount": live_count,
        "totalQuotes": len(quotes),
        "tradeDates": sample_dates,
    }

    with open(PICKS_PATH, "w", encoding="utf-8") as f:
        json.dump(picks_data, f, ensure_ascii=False, indent=2)

    # 7. 即時更新「推薦標的實戰績效追蹤牆」(data/signal_history.json)
    if history_data and isinstance(history_data.get("signals"), list):
        signals = history_data["signals"]
        for sig in signals:
            q = quotes.get(sig["code"])
            if not q or q["price"] <= 0:
                continue
            entry = safe_float(sig.get("entryPrice"), 0.0)
            if entry <= 0:
                continue
            cur_p = q["price"]
            ret_pct = round(((cur_p - entry) / entry) * 100.0, 2)
            sig["currentPrice"] = cur_p
            sig["todayChangePct"] = q["changePct"]
            sig["returnPct"] = ret_pct
            sig["maxReturnPct"] = round(max(safe_float(sig.get("maxReturnPct"), ret_pct), ret_pct), 2)
            try:
                d0 = datetime.strptime(sig["signalDate"], "%Y-%m-%d")
                d1 = datetime.strptime(today_str, "%Y-%m-%d")
                sig["daysElapsed"] = max(0, (d1 - d0).days)
            except Exception:
                pass

            ep = plan_by_code.get(sig["code"]) or {}
            if ep.get("trailingStopPrice"):
                prev_trail = safe_float(sig.get("trailingStopPrice"), 0.0)
                new_trail = safe_float(ep.get("trailingStopPrice"), 0.0)
                if sig["maxReturnPct"] >= 6.0:
                    new_trail = max(new_trail, entry)
                sig["trailingStopPrice"] = round(max(prev_trail, new_trail), 2)

            stop_p = safe_float(sig.get("stopLossPrice"), 0.0)
            trail_p = safe_float(sig.get("trailingStopPrice"), 0.0)
            if sig["maxReturnPct"] >= 9.0:
                sig["status"] = "已達分批鎖利 (+9%)"
            elif sig["maxReturnPct"] >= 6.0 and trail_p > 0 and cur_p <= trail_p:
                sig["status"] = "觸及移動停利保護"
            elif (stop_p > 0 and cur_p <= stop_p) or ret_pct <= -7.5:
                sig["status"] = "觸及停損防線"
            else:
                sig["status"] = "追蹤中"

        evaluated = [s for s in signals if s.get("daysElapsed", 0) >= 1 or s.get("returnPct", 0) != 0]
        wins = [s for s in evaluated if s.get("returnPct", 0) > 0 or s.get("maxReturnPct", 0) >= 9.0]
        win_rate = round((len(wins) / len(evaluated)) * 100.0, 1) if evaluated else 0.0
        avg_ret = round(sum(s.get("returnPct", 0) for s in evaluated) / len(evaluated), 2) if evaluated else 0.0

        history_data["updatedAt"] = ts_str
        history_data["summary"] = {
            "totalTracked": len(signals),
            "evaluatedCount": len(evaluated),
            "winRatePct": win_rate,
            "avgReturnPct": avg_ret,
        }
        with open(HISTORY_PATH, "w", encoding="utf-8") as f:
            json.dump(history_data, f, ensure_ascii=False, indent=2)
        print(f"  ✓ 已即時更新推薦標的戰績：{len(signals)} 筆（勝率 {win_rate}%，平均 {avg_ret:+.2f}%）")


if __name__ == "__main__":
    main()
