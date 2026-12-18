#!/usr/bin/env python3
"""
台股飆股必勝方程式 — 每日盤後自動抓取資料與 V5 推薦名單更新腳本
由 GitHub Actions (.github/workflows/daily-update.yml) 於每週一至週五台灣時間 16:30 自動執行。

資料來源（全免費公開官方 / 市場端點，零金鑰、零第三方套件依賴）：
1. 臺灣證券交易所 OpenAPI：
   - STOCK_DAY_ALL (上市個股日收盤價、漲跌、成交量)
   - BWIBBU_ALL (本益比 PE、殖利率、股價淨值比)
   - t187ap05_L (上市最新月營收與年增率 YoY)
2. 臺灣證券交易所 T86 三大法人買賣超日報（回溯近 7 個交易日計算投信連買天數與 5 日三大法人買超）
3. Yahoo Finance Chart API（抓取加權指數 ^TWII 與追蹤標的近 60 日日 K，計算 5/10/20/60MA、量比、20日乖離、RS 相對強度與 20 日走勢）
"""

import json
import os
import time
import urllib.request
from datetime import datetime, timedelta, timezone

TZ_TW = timezone(timedelta(hours=8))
OUTPUT_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "daily_picks.json")

# 核心追蹤標的池（涵蓋主流 AI、半導體設備、散熱、重電、生技隱眼、網通與權值龍頭）
UNIVERSE = [
    {"code": "6782", "name": "視陽", "sector": "生技隱形眼鏡", "market": "TW"},
    {"code": "3017", "name": "奇鋐", "sector": "AI 散熱模組", "market": "TW"},
    {"code": "2059", "name": "川湖", "sector": "AI 伺服器導軌", "market": "TW"},
    {"code": "2330", "name": "台積電", "sector": "晶圓代工", "market": "TW"},
    {"code": "3131", "name": "弘塑", "sector": "先進封裝設備", "market": "TWO"},
    {"code": "2345", "name": "智邦", "sector": "高速網通 / AI 交換器", "market": "TW"},
    {"code": "3653", "name": "健策", "sector": "AI 散熱模組", "market": "TW"},
    {"code": "2382", "name": "廣達", "sector": "AI 伺服器", "market": "TW"},
    {"code": "3665", "name": "貿聯-KY", "sector": "高速傳輸線材", "market": "TW"},
    {"code": "1519", "name": "華城", "sector": "重電綠能", "market": "TW"},
    {"code": "2454", "name": "聯發科", "sector": "IC 設計", "market": "TW"},
    {"code": "3324", "name": "雙鴻", "sector": "AI 散熱模組", "market": "TWO"},
    {"code": "2317", "name": "鴻海", "sector": "AI 伺服器", "market": "TW"},
    {"code": "3661", "name": "世芯-KY", "sector": "IC 設計", "market": "TW"},
    {"code": "2308", "name": "台達電", "sector": "AI 電源管理", "market": "TW"},
    {"code": "2383", "name": "台光電", "sector": "AI 銅箔基板 CCL", "market": "TW"},
    {"code": "6213", "name": "聯茂", "sector": "AI 銅箔基板 CCL", "market": "TW"},
    {"code": "3037", "name": "欣興", "sector": "ABF 載板", "market": "TW"},
    {"code": "3443", "name": "創意", "sector": "IC 設計 / ASIC", "market": "TW"},
    {"code": "3363", "name": "上詮", "sector": "矽光子 / CPO", "market": "TWO"},
    {"code": "3231", "name": "緯創", "sector": "AI 伺服器", "market": "TW"},
    {"code": "2603", "name": "長榮", "sector": "航運貨櫃", "market": "TW"},
    {"code": "2002", "name": "中鋼", "sector": "傳統鋼鐵", "market": "TW"},
]


def http_get_json(url: str, timeout: int = 12):
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def to_float(val, default=0.0):
    try:
        s = str(val).replace(",", "").replace("+", "").replace("X", "").strip()
        if not s or s in ("-", "--", "N/A", "None"):
            return default
        return float(s)
    except Exception:
        return default


def fetch_twse_pe_map():
    """抓取證交所個股本益比 (PE)"""
    pe_map = {}
    try:
        rows = http_get_json("https://openapi.twse.com.tw/v1/exchangeReport/BWIBBU_ALL")
        for r in rows:
            code = str(r.get("Code", "")).strip()
            pe = to_float(r.get("PEratio"), 0.0)
            if code and pe > 0:
                pe_map[code] = round(pe, 1)
    except Exception as e:
        print(f"[WARN] BWIBBU_ALL failed: {e}")
    return pe_map


def fetch_twse_revenue_yoy_map():
    """抓取證交所最新月營收年增率 YoY (%)"""
    rev_map = {}
    try:
        rows = http_get_json("https://openapi.twse.com.tw/v1/opendata/t187ap05_L")
        for r in rows:
            code = str(r.get("公司代號", "")).strip()
            yoy = to_float(r.get("營業收入-去年同月增減(%)"), None)
            if code and yoy is not None:
                rev_map[code] = round(yoy, 1)
    except Exception as e:
        print(f"[WARN] t187ap05_L failed: {e}")
    return rev_map


def fetch_twse_institutional_recent(max_days: int = 7):
    """回溯近 14 個日曆日抓取最近 max_days 個交易日的三大法人買賣超 (T86)"""
    now = datetime.now(TZ_TW)
    daily_records = []  # list of dict: code -> {trust_lots, total_lots}

    for offset in range(0, 15):
        if len(daily_records) >= max_days:
            break
        dt = now - timedelta(days=offset)
        if dt.weekday() >= 5:
            continue
        date_str = dt.strftime("%Y%m%d")
        url = f"https://www.twse.com.tw/rwd/zh/fund/T86?response=json&date={date_str}&selectType=ALLBUT0999"
        try:
            payload = http_get_json(url, timeout=10)
            if payload.get("stat") != "OK" or not payload.get("data"):
                continue
            day_map = {}
            for row in payload["data"]:
                if len(row) < 19:
                    continue
                code = str(row[0]).strip()
                # T86 欄位單位為「股」，除以 1000 換算成「張」
                # index 10: 投信買賣超股數, index 18: 三大法人買賣超股數
                trust_lots = round(to_float(row[10], 0.0) / 1000.0)
                total_lots = round(to_float(row[18], 0.0) / 1000.0)
                day_map[code] = {"trust": trust_lots, "total": total_lots}
            if day_map:
                daily_records.append(day_map)
                print(f"  ✓ T86 籌碼 {date_str}: {len(day_map)} 檔")
            time.sleep(0.35)
        except Exception:
            continue

    # 計算投信連買天數與近 5 日三大法人合計買超張數
    inst_summary = {}
    if not daily_records:
        return inst_summary

    all_codes = set().union(*[d.keys() for d in daily_records])
    for code in all_codes:
        streak = 0
        for d_map in daily_records:
            if d_map.get(code, {}).get("trust", 0) > 0:
                streak += 1
            else:
                break
        net5d = sum(d_map.get(code, {}).get("total", 0) for d_map in daily_records[:5])
        inst_summary[code] = {"trustBuyDays": streak, "instNet5d": int(net5d)}
    return inst_summary


def fetch_yahoo_ohlcv(symbol: str, range_str: str = "6mo"):
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range={range_str}&interval=1d"
    data = http_get_json(url, timeout=12)
    res = data["chart"]["result"][0]
    q = res["indicators"]["quote"][0]
    bars = []
    for i in range(len(res["timestamp"])):
        o, h, l, c, v = q["open"][i], q["high"][i], q["low"][i], q["close"][i], q["volume"][i]
        if None in (o, h, l, c) or c <= 0:
            continue
        bars.append({
            "open": float(o),
            "high": float(h),
            "low": float(l),
            "close": float(c),
            "volume": float(v or 0),
        })
    return bars


def evaluate_v5_score(stock):
    """與前端 js/formula.js 同步之 V5 三維 12 因子評分邏輯"""
    # 基本面
    rev = stock["revYoY"]
    f_rev = 35 if rev >= 40 else 29 if rev >= 25 else 22 if rev >= 15 else 14 if rev >= 5 else 8 if rev > 0 else 0
    eps = stock["epsYoY"]
    f_eps = 30 if eps >= 50 else 25 if eps >= 30 else 19 if eps >= 15 else 11 if eps > 0 else 0
    gm = stock["gmDelta"]
    f_gm = 20 if gm >= 2.0 else 16 if gm >= 1.0 else 12 if gm >= 0.3 else 7 if gm >= 0 else 0
    pe = stock["pe"]
    f_pe = 15 if (0 < pe <= 22) else 12 if (pe <= 30) else 8 if (pe <= 40) else 4
    f_score = f_rev + f_eps + f_gm + f_pe

    # 籌碼面
    td = stock["trustBuyDays"]
    c_trust = 35 if td >= 7 else 29 if td >= 5 else 22 if td >= 3 else 12 if td >= 1 else 0
    inst = stock["instNet5d"]
    c_inst = 25 if inst >= 5000 else 21 if inst >= 1500 else 15 if inst >= 300 else 9 if inst > 0 else 0
    big = stock["bigHolderDelta"]
    c_big = 25 if big >= 1.2 else 20 if big >= 0.6 else 14 if big >= 0.2 else 8 if big > 0 else 0
    mr = stock["marginRatio"]
    c_margin = 15 if mr <= 12 else 12 if mr <= 20 else 7 if mr <= 30 else 3
    c_score = c_trust + c_inst + c_big + c_margin

    # 技術面
    ma_pts = {"bullish_all": 35, "bullish_short": 24, "consolidation": 12, "bearish": 0}.get(stock["maAlign"], 12)
    vr = stock["volRatio"]
    t_vol = 25 if (1.8 <= vr <= 3.5) else 20 if vr > 3.5 else 18 if vr >= 1.3 else 11 if vr >= 1.0 else 5
    b20 = stock["bias20"]
    t_bias = 15 if (2 <= b20 <= 10) else 10 if (10 < b20 <= 14) else 11 if (0 <= b20 < 2) else 4 if b20 > 14 else 3
    mom_pts = {"golden_strong": 25, "bullish_hold": 20, "neutral": 10, "death": 0}.get(stock["momentum"], 10)
    t_score = ma_pts + t_vol + t_bias + mom_pts

    total = round(f_score * 0.35 + c_score * 0.35 + t_score * 0.30)
    sniper_ok = (
        total >= 80
        and f_score >= 60
        and c_score >= 65
        and t_score >= 60
        and td >= 3
        and (0 <= b20 <= 11)
        and stock["maAlign"] in ("bullish_all", "bullish_short")
    )
    return total, f_score, c_score, t_score, sniper_ok


def load_existing_stocks():
    if not os.path.exists(OUTPUT_PATH):
        return {}
    try:
        with open(OUTPUT_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        return {s["code"]: s for s in data.get("stocks", [])}
    except Exception:
        return {}


def main():
    now_tw = datetime.now(TZ_TW)
    print(f"[{now_tw.strftime('%Y-%m-%d %H:%M TST')}] 開始執行台股盤後資料同步與 V5 推薦名單計算...")

    existing_map = load_existing_stocks()
    pe_map = fetch_twse_pe_map()
    rev_map = fetch_twse_revenue_yoy_map()
    inst_map = fetch_twse_institutional_recent(max_days=7)

    # 1. 大盤加權指數 (^TWII) 多頭濾網計算
    market_info = {
        "close": 0,
        "ma20": 0,
        "ret20Pct": 0.0,
        "bullish": True,
        "statusText": "大盤多頭濾網：資料更新中",
    }
    try:
        twii = fetch_yahoo_ohlcv("^TWII", "3mo")
        if len(twii) >= 25:
            m_close = round(twii[-1]["close"], 1)
            m_ma20 = round(sum(b["close"] for b in twii[-20:]) / 20.0, 1)
            m_ma20_prev5 = sum(b["close"] for b in twii[-25:-5]) / 20.0
            m_slope = (m_ma20 - m_ma20_prev5) / m_ma20_prev5
            m_ret20 = round(((m_close - twii[-21]["close"]) / twii[-21]["close"]) * 100.0, 2)
            bullish = (m_close > m_ma20) and (m_slope >= -0.002)
            market_info = {
                "close": m_close,
                "ma20": m_ma20,
                "ret20Pct": m_ret20,
                "bullish": bullish,
                "statusText": (
                    f"加權指數 {m_close:,.1f} 站上月線 ({m_ma20:,.1f}) — 多頭濾網通過，可依 V5 紀律布局"
                    if bullish
                    else f"加權指數 {m_close:,.1f} 低於月線 ({m_ma20:,.1f}) — 空頭警戒，建議降低水位或觀望"
                ),
            }
            print(f"  ✓ 加權指數 ^TWII: {m_close} (20MA: {m_ma20}, bullish={bullish})")
    except Exception as e:
        print(f"[WARN] ^TWII fetch failed: {e}")

    # 2. 更新每檔追蹤標的
    updated_stocks = []
    for item in UNIVERSE:
        code = item["code"]
        prev = existing_map.get(code, {})
        symbol = f"{code}.{item['market']}"

        bars = []
        try:
            bars = fetch_yahoo_ohlcv(symbol, "6mo")
            time.sleep(0.18)
        except Exception as e:
            print(f"  ✗ {symbol} {item['name']} 抓取失敗 ({e})，沿用既有紀錄")

        if len(bars) >= 20:
            last = bars[-1]
            prev_bar = bars[-2]
            price = round(last["close"], 2)
            change_pct = round(((last["close"] - prev_bar["close"]) / prev_bar["close"]) * 100.0, 2)

            ma5 = sum(b["close"] for b in bars[-5:]) / 5.0
            ma10 = sum(b["close"] for b in bars[-10:]) / 10.0
            ma20 = sum(b["close"] for b in bars[-20:]) / 20.0
            ma60 = sum(b["close"] for b in bars[-min(60, len(bars)):]) / min(60, len(bars))

            avg_vol5 = sum(b["volume"] for b in bars[-6:-1]) / 5.0 if len(bars) >= 6 else last["volume"]
            vol_ratio = round(last["volume"] / max(1.0, avg_vol5), 2)
            bias20 = round(((price - ma20) / ma20) * 100.0, 2)
            ret5 = (price - bars[-6]["close"]) / bars[-6]["close"] if len(bars) >= 6 else 0.0
            ret20 = ((price - bars[-21]["close"]) / bars[-21]["close"]) * 100.0 if len(bars) >= 21 else 0.0

            if price > ma5 > ma10 > ma20 > ma60:
                ma_align = "bullish_all"
            elif price > ma20 and ma5 > ma20:
                ma_align = "bullish_short"
            elif price < ma20 and ma5 < ma20:
                ma_align = "bearish"
            else:
                ma_align = "consolidation"

            if price > ma5 and ma5 > ma10 and ret5 > 0.02 and change_pct > 0:
                momentum = "golden_strong"
            elif price > ma10 and ret5 > 0:
                momentum = "bullish_hold"
            elif price < ma10 and ret5 < -0.02:
                momentum = "death"
            else:
                momentum = "neutral"

            history = [round(b["close"], 2) for b in bars[-20:]]
        else:
            if not prev:
                continue
            price = prev["price"]
            change_pct = prev["changePct"]
            vol_ratio = prev["volRatio"]
            bias20 = prev["bias20"]
            ma_align = prev["maAlign"]
            momentum = prev["momentum"]
            history = prev["history"]
            ret20 = prev.get("ret20Pct", 0.0)

        rev_yoy = rev_map.get(code, prev.get("revYoY", 15.0))
        pe = pe_map.get(code, prev.get("pe", 22.0))
        inst_info = inst_map.get(code)
        trust_days = inst_info["trustBuyDays"] if inst_info else prev.get("trustBuyDays", 0)
        inst_net5d = inst_info["instNet5d"] if inst_info else prev.get("instNet5d", 0)

        # EPS 年增率、毛利率變動、大戶變動與融資使用率保留前值或依營收/法人動能估算
        eps_yoy = prev.get("epsYoY", round(rev_yoy * 1.15, 1))
        gm_delta = prev.get("gmDelta", 1.2 if rev_yoy >= 20 else 0.3)
        big_holder = prev.get("bigHolderDelta", round(0.9 if inst_net5d > 1000 else 0.2 if inst_net5d > 0 else -0.3, 2))
        margin_ratio = prev.get("marginRatio", 12.5)

        stock_obj = {
            "code": code,
            "name": item["name"],
            "sector": item["sector"],
            "price": price,
            "changePct": change_pct,
            "revYoY": rev_yoy,
            "epsYoY": eps_yoy,
            "gmDelta": gm_delta,
            "pe": pe,
            "trustBuyDays": trust_days,
            "instNet5d": inst_net5d,
            "bigHolderDelta": big_holder,
            "marginRatio": margin_ratio,
            "maAlign": ma_align,
            "volRatio": vol_ratio,
            "bias20": bias20,
            "momentum": momentum,
            "ret20Pct": round(ret20, 2),
            "rsBeatMarket": ret20 > market_info["ret20Pct"],
            "history": history,
        }
        updated_stocks.append(stock_obj)

    if not updated_stocks:
        print("[ERROR] 無法更新任何標的，保留原有 daily_picks.json")
        return

    # 3. 產出今日 V5 精選推薦前 5 名
    scored = []
    for s in updated_stocks:
        total, f_s, c_s, t_s, sniper_ok = evaluate_v5_score(s)
        scored.append((sniper_ok, total, s["ret20Pct"], s))
    scored.sort(key=lambda x: (x[0], x[1], x[2]), reverse=True)

    v5_top = [
        {
            "code": s["code"],
            "name": s["name"],
            "sector": s["sector"],
            "price": s["price"],
            "changePct": s["changePct"],
            "score": total,
            "sniperQualified": sniper_ok,
            "revYoY": s["revYoY"],
            "trustBuyDays": s["trustBuyDays"],
        }
        for sniper_ok, total, _, s in scored[:5]
    ]

    output = {
        "updatedAt": now_tw.strftime("%Y-%m-%d %H:%M TST"),
        "source": "GitHub Actions 每日盤後自動排程（TWSE OpenAPI + T86 籌碼 + Yahoo Finance 日K）",
        "market": market_info,
        "v5TopPicks": v5_top,
        "stocks": updated_stocks,
    }

    os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)
    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"✓ 已寫入 {OUTPUT_PATH}（共 {len(updated_stocks)} 檔，V5 精選首名：{v5_top[0]['code']} {v5_top[0]['name']} {v5_top[0]['score']}分）")


if __name__ == "__main__":
    main()
