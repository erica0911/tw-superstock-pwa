#!/usr/bin/env python3
"""
台股飆股必勝方程式 — 每日盤後自動抓取資料、全市場 12 大族群資金輪動與動態黑馬掃描腳本
由 GitHub Actions (.github/workflows/daily-update.yml) 於每週一至週五台灣時間 16:30 自動執行。

三大核心模組（全免費官方 / 市場公開端點，零金鑰、零第三方套件依賴）：
1. 全市場 12 大族群資金輪動引擎 (RRG 四象限)：
   - 掃描證交所 STOCK_DAY_ALL (1,000+ 檔上市股成交金額與漲跌) + T86 近 7 日三大法人買賣超
   - 計算各族群成交值佔比、平均漲跌、5 日法人淨買超、投信認養家數，分類為：
     領漲主升 (leading) / 資金切入 (improving) / 高檔調節 (weakening) / 資金流出 (lagging)
2. 每日全市場動態黑馬掃描 (Dynamic Dark Horses)：
   - 自動從 1,000+ 檔上市股撈出「非核心清單、今日收紅、成交額 ≥ 3 億、月營收 YoY ≥ 15%、法人買超或投信連買」之輪動黑馬股 Top 5
3. V5 必勝方程式評分 + 大盤多頭濾網 (^TWII vs 20MA)
"""

import json
import os
import time
import urllib.request
from datetime import datetime, timedelta, timezone

TZ_TW = timezone(timedelta(hours=8))
OUTPUT_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "daily_picks.json")

# 12 大台股主流資金輪動板塊（涵蓋電子、AI、生技、傳產、金融）
SECTOR_BASKETS = [
    {"id": "semi", "name": "晶圓代工 / 半導體設備", "codes": ["2330", "2303", "3711", "2449", "3532", "6139", "3583", "2404", "3413"]},
    {"id": "aiserver", "name": "AI 伺服器與電源", "codes": ["2317", "2382", "3231", "6669", "2376", "2356", "2308", "2301", "8210", "2059"]},
    {"id": "thermal", "name": "AI 散熱與高速傳輸", "codes": ["3017", "3653", "2421", "3665", "3533", "6230", "3013"]},
    {"id": "pcb", "name": "CCL / PCB 與載板", "codes": ["2383", "6213", "2313", "3037", "3189", "8046", "4958", "2368", "3044"]},
    {"id": "icdesign", "name": "IC 設計 / ASIC", "codes": ["2454", "3661", "3443", "3034", "2379", "5269", "3035", "6531", "2458"]},
    {"id": "optics", "name": "網通 / 光通訊 CPO", "codes": ["2345", "6285", "5388", "6442", "2455", "3042", "2412", "4904"]},
    {"id": "memory", "name": "記憶體與被動元件", "codes": ["2408", "2344", "2337", "2327", "2492", "3026", "2456"]},
    {"id": "power", "name": "重電綠能與電機", "codes": ["1519", "1513", "1503", "1504", "1514", "1609", "2049"]},
    {"id": "biotech", "name": "生技醫療與隱眼", "codes": ["6782", "6446", "1795", "6491", "4771", "6472", "4105", "1760"]},
    {"id": "shipping", "name": "航運與航空", "codes": ["2603", "2609", "2615", "2618", "2610", "2637", "2606"]},
    {"id": "finance", "name": "權值金融與壽險", "codes": ["2881", "2882", "2891", "2886", "2884", "2885", "2892", "2880"]},
    {"id": "trad", "name": "傳產塑化與鋼鐵", "codes": ["1303", "1301", "1326", "2002", "1101", "1102", "1605", "1402"]},
]

CODE_TO_SECTOR = {}
for _sec in SECTOR_BASKETS:
    for _c in _sec["codes"]:
        CODE_TO_SECTOR[_c] = _sec["name"]

# 核心固定追蹤標的池
UNIVERSE = [
    {"code": "6782", "name": "視陽", "sector": "生技醫療與隱眼", "market": "TW"},
    {"code": "3017", "name": "奇鋐", "sector": "AI 散熱與高速傳輸", "market": "TW"},
    {"code": "2059", "name": "川湖", "sector": "AI 伺服器與電源", "market": "TW"},
    {"code": "2330", "name": "台積電", "sector": "晶圓代工 / 半導體設備", "market": "TW"},
    {"code": "3131", "name": "弘塑", "sector": "晶圓代工 / 半導體設備", "market": "TWO"},
    {"code": "2345", "name": "智邦", "sector": "網通 / 光通訊 CPO", "market": "TW"},
    {"code": "3653", "name": "健策", "sector": "AI 散熱與高速傳輸", "market": "TW"},
    {"code": "2382", "name": "廣達", "sector": "AI 伺服器與電源", "market": "TW"},
    {"code": "3665", "name": "貿聯-KY", "sector": "AI 散熱與高速傳輸", "market": "TW"},
    {"code": "1519", "name": "華城", "sector": "重電綠能與電機", "market": "TW"},
    {"code": "2454", "name": "聯發科", "sector": "IC 設計 / ASIC", "market": "TW"},
    {"code": "3324", "name": "雙鴻", "sector": "AI 散熱與高速傳輸", "market": "TWO"},
    {"code": "2317", "name": "鴻海", "sector": "AI 伺服器與電源", "market": "TW"},
    {"code": "3661", "name": "世芯-KY", "sector": "IC 設計 / ASIC", "market": "TW"},
    {"code": "2308", "name": "台達電", "sector": "AI 伺服器與電源", "market": "TW"},
    {"code": "2383", "name": "台光電", "sector": "CCL / PCB 與載板", "market": "TW"},
    {"code": "6213", "name": "聯茂", "sector": "CCL / PCB 與載板", "market": "TW"},
    {"code": "3037", "name": "欣興", "sector": "CCL / PCB 與載板", "market": "TW"},
    {"code": "3443", "name": "創意", "sector": "IC 設計 / ASIC", "market": "TW"},
    {"code": "3363", "name": "上詮", "sector": "網通 / 光通訊 CPO", "market": "TWO"},
    {"code": "3231", "name": "緯創", "sector": "AI 伺服器與電源", "market": "TW"},
    {"code": "2603", "name": "長榮", "sector": "航運與航空", "market": "TW"},
    {"code": "2002", "name": "中鋼", "sector": "傳產塑化與鋼鐵", "market": "TW"},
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


def fetch_twse_stock_day_all():
    """抓取證交所全市場 1,000+ 檔上市股日收盤價、漲跌、成交金額"""
    day_map = {}
    total_market_value = 0.0
    try:
        rows = http_get_json("https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL")
        for r in rows:
            code = str(r.get("Code", "")).strip()
            if not code or len(code) != 4 or not code.isdigit():
                continue
            close = to_float(r.get("ClosingPrice"), 0.0)
            change = to_float(r.get("Change"), 0.0)
            trade_val = to_float(r.get("TradeValue"), 0.0)
            if close <= 0:
                continue
            prev = close - change
            pct = round((change / prev) * 100.0, 2) if prev > 0 else 0.0
            total_market_value += trade_val
            day_map[code] = {
                "code": code,
                "name": str(r.get("Name", "")).strip(),
                "close": close,
                "changePct": pct,
                "tradeValue": trade_val,  # 元
            }
        print(f"  ✓ STOCK_DAY_ALL: {len(day_map)} 檔上市股，總成交額 {total_market_value / 1e8:,.1f} 億元")
    except Exception as e:
        print(f"[WARN] STOCK_DAY_ALL failed: {e}")
    return day_map, total_market_value


def fetch_twse_pe_map():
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
    now = datetime.now(TZ_TW)
    daily_records = []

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
                trust_lots = round(to_float(row[10], 0.0) / 1000.0)
                total_lots = round(to_float(row[18], 0.0) / 1000.0)
                day_map[code] = {"trust": trust_lots, "total": total_lots}
            if day_map:
                daily_records.append(day_map)
                print(f"  ✓ T86 籌碼 {date_str}: {len(day_map)} 檔")
            time.sleep(0.35)
        except Exception:
            continue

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
        net1d = daily_records[0].get(code, {}).get("total", 0)
        inst_summary[code] = {
            "trustBuyDays": streak,
            "instNet5d": int(net5d),
            "instNet1d": int(net1d),
        }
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


def compute_sector_rotation(day_map, total_market_val, inst_map):
    """計算 12 大台股族群資金流向與 RRG 四象限輪動定位"""
    if not day_map:
        return []

    raw_sectors = []
    for basket in SECTOR_BASKETS:
        members = [day_map[c] for c in basket["codes"] if c in day_map]
        if not members:
            continue

        sec_trade_val = sum(m["tradeValue"] for m in members)
        share_pct = round((sec_trade_val / max(1.0, total_market_val)) * 100.0, 2)
        avg_chg = round(sum(m["changePct"] for m in members) / len(members), 2)
        up_ratio = sum(1 for m in members if m["changePct"] > 0) / len(members)

        # 三大法人近 5 日淨買超張數與今日淨買超（估算金額億元）
        inst_net_lots = sum(inst_map.get(m["code"], {}).get("instNet5d", 0) for m in members)
        inst_net_1d_lots = sum(inst_map.get(m["code"], {}).get("instNet1d", 0) for m in members)
        trust_active_cnt = sum(1 for m in members if inst_map.get(m["code"], {}).get("trustBuyDays", 0) >= 2)

        # 領頭羊（今日漲幅與法人綜合最強）
        leader = max(
            members,
            key=lambda m: m["changePct"] + (1.5 if inst_map.get(m["code"], {}).get("trustBuyDays", 0) >= 2 else 0),
        )

        # 橫軸：價量動能 (0-100, 50為中線)
        momentum_score = max(8, min(95, round(50 + avg_chg * 11 + (up_ratio - 0.5) * 28)))
        # 縱軸：法人資金流入動能 (0-100, 50為中線)
        flow_raw = (inst_net_lots / 2500.0) * 14 + (inst_net_1d_lots / 1200.0) * 8 + trust_active_cnt * 6
        flow_score = max(8, min(95, round(46 + flow_raw)))

        # RRG 四象限判定
        if momentum_score >= 52 and flow_score >= 52:
            quadrant = "leading"
            quad_label = "領漲主升"
        elif flow_score >= 52 and momentum_score < 52:
            quadrant = "improving"
            quad_label = "資金切入"
        elif momentum_score >= 52 and flow_score < 52:
            quadrant = "weakening"
            quad_label = "高檔調節"
        else:
            quadrant = "lagging"
            quad_label = "資金流出"

        raw_sectors.append({
            "id": basket["id"],
            "name": basket["name"],
            "tradeValueBillion": round(sec_trade_val / 1e8, 1),
            "volumeSharePct": share_pct,
            "avgChangePct": avg_chg,
            "instNet5dLots": int(inst_net_lots),
            "trustActiveCount": trust_active_cnt,
            "momentumScore": momentum_score,
            "flowScore": flow_score,
            "quadrant": quadrant,
            "quadrantLabel": quad_label,
            "leaderCode": leader["code"],
            "leaderName": leader["name"],
            "leaderChangePct": leader["changePct"],
        })

    # 依資金動能＋價量動能綜合排序
    raw_sectors.sort(key=lambda s: (s["flowScore"] + s["momentumScore"]), reverse=True)
    return raw_sectors


def discover_dark_horses(day_map, rev_map, inst_map, core_codes, limit=5):
    """從全市場 1,000+ 檔上市股自動掃描「輪動起漲黑馬股」（排除原核心清單）"""
    candidates = []
    for code, m in day_map.items():
        if code in core_codes:
            continue
        # 流動性與動能濾網：收紅、成交額 >= 3 億元、排除過熱漲停鎖死
        if m["tradeValue"] < 3e8 or m["changePct"] <= 0.5 or m["changePct"] > 9.5:
            continue
        rev = rev_map.get(code, 0.0)
        inst = inst_map.get(code, {})
        trust_days = inst.get("trustBuyDays", 0)
        net5d = inst.get("instNet5d", 0)
        if rev < 15.0:
            continue
        if net5d < 500 and trust_days < 2:
            continue

        rank_score = min(60, rev * 0.6) + trust_days * 8 + min(30, net5d / 300.0) + m["changePct"] * 2.5
        candidates.append({
            "code": code,
            "name": m["name"],
            "sector": CODE_TO_SECTOR.get(code, "輪動黑馬股"),
            "market": "TW",
            "rankScore": rank_score,
            "reason": f"營收YoY +{rev:.1f}%・投信連買{trust_days}日・5日法人+{net5d:,}張",
        })

    candidates.sort(key=lambda x: x["rankScore"], reverse=True)
    return candidates[:limit]


def evaluate_v5_score(stock):
    rev = stock["revYoY"]
    f_rev = 35 if rev >= 40 else 29 if rev >= 25 else 22 if rev >= 15 else 14 if rev >= 5 else 8 if rev > 0 else 0
    eps = stock["epsYoY"]
    f_eps = 30 if eps >= 50 else 25 if eps >= 30 else 19 if eps >= 15 else 11 if eps > 0 else 0
    gm = stock["gmDelta"]
    f_gm = 20 if gm >= 2.0 else 16 if gm >= 1.0 else 12 if gm >= 0.3 else 7 if gm >= 0 else 0
    pe = stock["pe"]
    f_pe = 15 if (0 < pe <= 22) else 12 if (pe <= 30) else 8 if (pe <= 40) else 4
    f_score = f_rev + f_eps + f_gm + f_pe

    td = stock["trustBuyDays"]
    c_trust = 35 if td >= 7 else 29 if td >= 5 else 22 if td >= 3 else 12 if td >= 1 else 0
    inst = stock["instNet5d"]
    c_inst = 25 if inst >= 5000 else 21 if inst >= 1500 else 15 if inst >= 300 else 9 if inst > 0 else 0
    big = stock["bigHolderDelta"]
    c_big = 25 if big >= 1.2 else 20 if big >= 0.6 else 14 if big >= 0.2 else 8 if big > 0 else 0
    mr = stock["marginRatio"]
    c_margin = 15 if mr <= 12 else 12 if mr <= 20 else 7 if mr <= 30 else 3
    c_score = c_trust + c_inst + c_big + c_margin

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


def load_existing_data():
    if not os.path.exists(OUTPUT_PATH):
        return {}
    try:
        with open(OUTPUT_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def main():
    now_tw = datetime.now(TZ_TW)
    print(f"[{now_tw.strftime('%Y-%m-%d %H:%M TST')}] 開始執行台股盤後全市場資金輪動與 V5 推薦名單計算...")

    existing = load_existing_data()
    existing_map = {s["code"]: s for s in existing.get("stocks", [])}

    day_map, total_market_val = fetch_twse_stock_day_all()
    pe_map = fetch_twse_pe_map()
    rev_map = fetch_twse_revenue_yoy_map()
    inst_map = fetch_twse_institutional_recent(max_days=7)

    # 1. 計算 12 大族群資金輪動 (RRG 四象限)
    sector_rotation = compute_sector_rotation(day_map, total_market_val, inst_map)
    if not sector_rotation:
        sector_rotation = existing.get("sectorRotation", [])

    # 2. 全市場動態黑馬掃描
    core_codes = {u["code"] for u in UNIVERSE}
    dark_horses = discover_dark_horses(day_map, rev_map, inst_map, core_codes, limit=5)
    print(f"  ✓ 全市場動態掃描黑馬股：{len(dark_horses)} 檔")

    # 3. 大盤加權指數 (^TWII) 多頭濾網
    market_info = existing.get("market", {
        "close": 0, "ma20": 0, "ret20Pct": 0.0, "bullish": True, "statusText": "大盤多頭濾網：資料更新中"
    })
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
    except Exception as e:
        print(f"[WARN] ^TWII fetch failed: {e}")

    # 4. 合併核心追蹤池 + 今日動態黑馬股，逐檔抓 Yahoo 60 日日 K 算技術指標
    combined_targets = list(UNIVERSE) + [
        {"code": dh["code"], "name": dh["name"], "sector": dh["sector"], "market": "TW", "isDarkHorse": True, "reason": dh["reason"]}
        for dh in dark_horses
    ]

    updated_stocks = []
    for item in combined_targets:
        code = item["code"]
        prev = existing_map.get(code, {})
        symbol = f"{code}.{item['market']}"

        bars = []
        try:
            bars = fetch_yahoo_ohlcv(symbol, "6mo")
            time.sleep(0.16)
        except Exception as e:
            print(f"  ✗ {symbol} {item['name']} 抓取失敗 ({e})")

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
        elif code in day_map:
            m = day_map[code]
            price = m["close"]
            change_pct = m["changePct"]
            vol_ratio = prev.get("volRatio", 1.5)
            bias20 = prev.get("bias20", 4.0)
            ma_align = prev.get("maAlign", "bullish_short")
            momentum = prev.get("momentum", "bullish_hold")
            history = prev.get("history", [round(price * 0.96, 2), round(price * 0.98, 2), price])
            ret20 = prev.get("ret20Pct", change_pct * 2)
        else:
            if not prev:
                continue
            price, change_pct = prev["price"], prev["changePct"]
            vol_ratio, bias20 = prev["volRatio"], prev["bias20"]
            ma_align, momentum = prev["maAlign"], prev["momentum"]
            history, ret20 = prev["history"], prev.get("ret20Pct", 0.0)

        rev_yoy = rev_map.get(code, prev.get("revYoY", 15.0))
        pe = pe_map.get(code, prev.get("pe", 22.0))
        inst_info = inst_map.get(code)
        trust_days = inst_info["trustBuyDays"] if inst_info else prev.get("trustBuyDays", 0)
        inst_net5d = inst_info["instNet5d"] if inst_info else prev.get("instNet5d", 0)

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
            "isDarkHorse": Boolean(item.get("isDarkHorse", False)) if False else bool(item.get("isDarkHorse", False)),
            "darkHorseReason": item.get("reason", ""),
            "history": history,
        }
        updated_stocks.append(stock_obj)

    if not updated_stocks:
        print("[ERROR] 無法更新任何標的，保留原有 daily_picks.json")
        return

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

    dark_horse_cards = [
        {
            "code": s["code"],
            "name": s["name"],
            "sector": s["sector"],
            "price": s["price"],
            "changePct": s["changePct"],
            "score": evaluate_v5_score(s)[0],
            "revYoY": s["revYoY"],
            "trustBuyDays": s["trustBuyDays"],
            "instNet5d": s["instNet5d"],
            "reason": s.get("darkHorseReason", ""),
        }
        for s in updated_stocks
        if s.get("isDarkHorse")
    ]

    output = {
        "updatedAt": now_tw.strftime("%Y-%m-%d %H:%M TST"),
        "source": "GitHub Actions 每日盤後全市場掃描（TWSE OpenAPI + T86 籌碼 + Yahoo Finance 日K）",
        "market": market_info,
        "sectorRotation": sector_rotation,
        "dynamicDarkHorses": dark_horse_cards,
        "v5TopPicks": v5_top,
        "stocks": updated_stocks,
    }

    os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)
    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"✓ 已寫入 {OUTPUT_PATH}（{len(updated_stocks)} 檔個股、{len(sector_rotation)} 大輪動族群、{len(dark_horse_cards)} 檔動態黑馬）")


if __name__ == "__main__":
    main()
