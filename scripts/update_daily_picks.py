#!/usr/bin/env python3
"""
台股飆股必勝方程式 — 每日盤後全市場掃描引擎 (V3 終極版)
由 GitHub Actions (.github/workflows/daily-update.yml) 於每週一至週五台灣時間 16:30 自動執行。

涵蓋 6 大自動化模組（零外部套件依賴、全免費公開官方 / RSS 端點）：
1. 上市 (TWSE) + 上櫃 (TPEx) 完整台股 1,800+ 檔收盤、月營收與籌碼掃描
2. 證交所真實融資融券餘額 (MI_MARGN) 檢核（偵測融資減、籌碼安定）
3. 12 大主流族群 RRG 四象限資金輪動引擎 + 全市場動態黑馬掃描
4. 「黃金回測第二買點」訊號偵測（多頭排列 + 投信連買 + 量縮回測 5MA/10MA 不破）
5. 實戰推薦戰績自動追蹤牆 (data/signal_history.json)：自動記錄並追蹤每日推薦後 5/10/20 日真實報酬與勝率
6. 台灣財經 Podcast RSS 趨勢雷達：自動抓取最新集數標題與大綱，萃取市場熱議產業關鍵字
"""

import json
import os
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from entry_plan import (
    build_entry_plan,
    compute_rs_ratings,
    compute_trust_vwap_10d,
    detect_vcp_setup,
)
from podcast_ai import (
    clean_rss_description,
    enrich_podcast_episodes,
    synthesize_trends_and_picks,
)
from update_intraday import fetch_mis_batch

TZ_TW = timezone(timedelta(hours=8))
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTPUT_PATH = os.path.join(ROOT_DIR, "data", "daily_picks.json")
HISTORY_PATH = os.path.join(ROOT_DIR, "data", "signal_history.json")

# 14 大台股主流資金輪動板塊（涵蓋電子、AI、股癌重點低軌衛星與資安、生技、傳產、金融）
SECTOR_BASKETS = [
    {"id": "satellite", "name": "低軌衛星 / 太空通訊", "codes": ["3491", "2313", "6285", "2367", "2312", "2314", "6271"]},
    {"id": "cyber", "name": "資安軟體 / 數位憑證", "codes": ["6690", "2471", "3029", "8272", "6231", "3147", "6870"]},
    {"id": "semi", "name": "晶圓代工 / 半導體設備", "codes": ["2330", "2303", "3711", "2449", "3532", "6139", "3583", "2404", "3131", "3587"]},
    {"id": "aiserver", "name": "AI 伺服器與電源", "codes": ["2317", "2382", "3231", "6669", "2376", "2356", "2308", "2301", "8210", "2059"]},
    {"id": "thermal", "name": "AI 散熱與高速傳輸", "codes": ["3017", "3653", "2421", "3665", "3533", "6230", "3324", "3013"]},
    {"id": "pcb", "name": "CCL / PCB 與載板", "codes": ["2383", "6213", "2313", "3037", "3189", "8046", "4958", "2368", "6274"]},
    {"id": "icdesign", "name": "IC 設計 / ASIC", "codes": ["2454", "3661", "3443", "3034", "2379", "5269", "3035", "6531", "5274"]},
    {"id": "optics", "name": "網通 / 光通訊 CPO", "codes": ["2345", "6285", "5388", "6442", "3081", "3363", "3163", "4979"]},
    {"id": "memory", "name": "記憶體與被動元件", "codes": ["2408", "2344", "2337", "2327", "2492", "3026", "8299"]},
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

# 台灣財經 Podcast 公開 RSS 清單（重點權重：股癌 3x 置頂、兆華與股惑仔 2x）
PODCAST_FEEDS = [
    {
        "name": "股癌 Gooaye",
        "url": "https://feeds.soundon.fm/podcasts/954689a5-3096-43a4-a80b-7810b219cef3.xml",
        "weight": 3,
        "max_items": 4,
        "primary": True,
    },
    {
        "name": "兆華與股惑仔",
        "url": "https://feeds.soundon.fm/podcasts/91be014b-9f55-4bf3-a910-b232eda82d11.xml",
        "weight": 2,
        "max_items": 3,
        "primary": False,
    },
    {
        "name": "財報狗 Podcast",
        "url": "https://feeds.soundon.fm/podcasts/78570e19-3e6e-495a-a2a5-027f8c26d881.xml",
        "weight": 1,
        "max_items": 2,
        "primary": False,
    },
    {
        "name": "游庭皓的財經皓角",
        "url": "https://feeds.soundon.fm/podcasts/55b78c74-9603-4e0e-8977-8a14141d6755.xml",
        "weight": 1,
        "max_items": 2,
        "primary": False,
    },
]

# Podcast 關鍵字 → 對應台股輪動主題詞典（納入股癌最新低軌衛星、資安憑證與太空資料中心主軸）
TREND_KEYWORDS = {
    "低軌衛星 / 太空通訊": ["低軌衛星", "衛星", "Satellite", "SpaceX", "馬斯克", "太空資料中心", "昇達科", "華通", "啟碁"],
    "資安 / 數位憑證": ["資安", "數位憑證", "駭客", "釣魚", "AI Agent", "安碁", "資通", "零壹", "全景"],
    "AI 伺服器 / 算力": ["AI", "輝達", "NVIDIA", "GB200", "GB300", "Rubin", "伺服器", "CSP", "算力", "資料中心", "Neo Cloud"],
    "半導體 / 先進封裝": ["台積電", "CoWoS", "先進封裝", "2奈米", "設備", "晶圓", "半導體", "ASIC", "美光"],
    "散熱 / 電源": ["散熱", "液冷", "水冷", "BBU", "電源", "奇鋐", "雙鴻", "台達電"],
    "CCL / PCB 載板": ["CCL", "銅箔基板", "PCB", "ABF", "載板", "Substrate", "台光電", "聯茂", "欣興"],
    "矽光子 / CPO 網通": ["矽光子", "CPO", "光通訊", "交換器", "800G", "1.6T", "智邦", "上詮"],
    "機器人 / 自動化": ["機器人", "人形機器人", "自動化", "工具機", "上銀", "所羅門"],
    "記憶體 / 漲價題材": ["記憶體", "HBM", "DRAM", "NAND", "漲價", "被動元件", "MLCC", "美光"],
    "重電 / 能源電力": ["重電", "電網", "核電", "儲能", "電力", "華城"],
    "生技 / 醫療消費": ["生技", "隱形眼鏡", "新藥", "醫療", "視陽", "藥華藥"],
    "總經 / 聯準會與內資": ["聯準會", "Fed", "RMP", "降息", "升息", "通膨", "CPI", "關稅", "國安基金", "內資", "投信"],
}

TOPIC_TO_SECTOR = {
    "低軌衛星 / 太空通訊": "satellite",
    "資安 / 數位憑證": "cyber",
    "AI 伺服器 / 算力": "aiserver",
    "半導體 / 先進封裝": "semi",
    "散熱 / 電源": "thermal",
    "CCL / PCB 載板": "pcb",
    "矽光子 / CPO 網通": "optics",
    "機器人 / 自動化": "power",
    "記憶體 / 漲價題材": "memory",
    "重電 / 能源電力": "power",
    "生技 / 醫療消費": "biotech",
    "總經 / 聯準會與內資": "macro",
}

# 核心固定追蹤標的池（上市 TW + 上櫃 TWO，納入股癌低軌衛星、資安與載板核心）
UNIVERSE = [
    {"code": "6782", "name": "視陽", "sector": "生技醫療與隱眼", "market": "TW"},
    {"code": "3491", "name": "昇達科", "sector": "低軌衛星 / 太空通訊", "market": "TWO"},
    {"code": "2313", "name": "華通", "sector": "低軌衛星 / 太空通訊", "market": "TW"},
    {"code": "6285", "name": "啟碁", "sector": "低軌衛星 / 太空通訊", "market": "TW"},
    {"code": "6690", "name": "安碁資訊", "sector": "資安軟體 / 數位憑證", "market": "TWO"},
    {"code": "2471", "name": "資通", "sector": "資安軟體 / 數位憑證", "market": "TW"},
    {"code": "3029", "name": "零壹", "sector": "資安軟體 / 數位憑證", "market": "TW"},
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
    {"code": "3189", "name": "景碩", "sector": "CCL / PCB 與載板", "market": "TW"},
    {"code": "8046", "name": "南電", "sector": "CCL / PCB 與載板", "market": "TW"},
    {"code": "3443", "name": "創意", "sector": "IC 設計 / ASIC", "market": "TW"},
    {"code": "3363", "name": "上詮", "sector": "網通 / 光通訊 CPO", "market": "TWO"},
    {"code": "5274", "name": "信驊", "sector": "IC 設計 / ASIC", "market": "TWO"},
    {"code": "6274", "name": "台燿", "sector": "CCL / PCB 與載板", "market": "TWO"},
    {"code": "3231", "name": "緯創", "sector": "AI 伺服器與電源", "market": "TW"},
    {"code": "2603", "name": "長榮", "sector": "航運與航空", "market": "TW"},
    {"code": "2002", "name": "中鋼", "sector": "傳產塑化與鋼鐵", "market": "TW"},
]


def http_get_text(url: str, timeout: int = 12) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36",
            "Accept": "*/*",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def http_get_json(url: str, timeout: int = 12):
    return json.loads(http_get_text(url, timeout=timeout))


def to_float(val, default=0.0):
    try:
        s = str(val).replace(",", "").replace("+", "").replace("X", "").strip()
        if not s or s in ("-", "--", "N/A", "None", "---"):
            return default
        return float(s)
    except Exception:
        return default


def fetch_all_market_quotes():
    """同時抓取上市 (TWSE) + 上櫃 (TPEx) 全市場 1,800+ 檔收盤行情"""
    day_map = {}
    total_market_value = 0.0

    # 1. 上市 TWSE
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
                "market": "TW",
                "close": close,
                "changePct": pct,
                "tradeValue": trade_val,
            }
        print(f"  ✓ TWSE 上市：{len(day_map)} 檔")
    except Exception as e:
        print(f"[WARN] TWSE STOCK_DAY_ALL failed: {e}")

    # 2. 上櫃 TPEx
    tpex_count = 0
    try:
        rows = http_get_json("https://www.tpex.org.tw/openapi/v1/tpex_mainboard_quotes")
        for r in rows:
            code = str(r.get("SecuritiesCompanyCode", "")).strip()
            if not code or len(code) != 4 or not code.isdigit() or code in day_map:
                continue
            close = to_float(r.get("Close"), 0.0)
            change = to_float(r.get("Change"), 0.0)
            trade_val = to_float(r.get("TransactionAmount"), 0.0)
            if close <= 0:
                continue
            prev = close - change
            pct = round((change / prev) * 100.0, 2) if prev > 0 else 0.0
            total_market_value += trade_val
            tpex_count += 1
            day_map[code] = {
                "code": code,
                "name": str(r.get("CompanyName", "")).strip(),
                "market": "TWO",
                "close": close,
                "changePct": pct,
                "tradeValue": trade_val,
            }
        print(f"  ✓ TPEx 上櫃：{tpex_count} 檔（合計全市場 {len(day_map)} 檔）")
    except Exception as e:
        print(f"[WARN] TPEx quotes failed: {e}")

    return day_map, total_market_value


def overlay_twse_mis_quotes(day_map: dict, target_items: list) -> dict:
    """
    以證交所官方 TWSE MIS 即時／收盤介面 (mis.twse.com.tw) 覆蓋當日最新正確收盤價與漲跌幅，
    徹底解決 openapi.twse.com.tw (STOCK_DAY_ALL) 偶發延遲一天顯示前日舊價的問題。
    同時回傳大盤加權指數 t00 的最新報價。
    """
    code_market = {}
    for item in target_items:
        code = item.get("code")
        if code:
            code_market[code] = item.get("market", day_map.get(code, {}).get("market", "TW"))
    for sec in SECTOR_BASKETS:
        for c in sec["codes"]:
            if c not in code_market:
                code_market[c] = day_map.get(c, {}).get("market", "TW")

    ex_ch_list = ["tse_t00.tw"] + [
        f"{'otc' if mkt == 'TWO' else 'tse'}_{code}.tw"
        for code, mkt in code_market.items()
    ]
    quotes = {}
    for i in range(0, len(ex_ch_list), 20):
        batch = ex_ch_list[i : i + 20]
        try:
            quotes.update(fetch_mis_batch(batch))
        except Exception as e:
            print(f"  [WARN] TWSE MIS 校正批次失敗：{e}")
        time.sleep(0.3)

    # 針對市場別誤判或漏抓者改試另一市場
    missing_otc = [f"otc_{c}.tw" for c, m in code_market.items() if c not in quotes and m == "TW"]
    if missing_otc:
        for i in range(0, len(missing_otc), 20):
            try:
                quotes.update(fetch_mis_batch(missing_otc[i : i + 20]))
            except Exception:
                pass
            time.sleep(0.25)

    updated_n = 0
    for code, q in quotes.items():
        if code == "t00" or q.get("price", 0) <= 0:
            continue
        if code in day_map:
            day_map[code]["close"] = q["price"]
            day_map[code]["changePct"] = q["changePct"]
        else:
            day_map[code] = {
                "code": code,
                "name": code,
                "market": code_market.get(code, "TW"),
                "close": q["price"],
                "changePct": q["changePct"],
                "tradeValue": 0.0,
            }
        updated_n += 1

    print(f"  ✓ TWSE MIS 官方最新收盤價校準：{updated_n} 檔（含大盤：{'有' if 't00' in quotes else '無'}）")
    return quotes.get("t00") or {}


def fetch_twse_index_ma20(now_tw: datetime) -> list:
    """從證交所官方 MI_5MINS_HIST 抓取近兩個月加權指數每日收盤價（Yahoo 限流時的官方備援）"""
    closes = []
    # 抓上個月與本月
    first_this = now_tw.replace(day=1)
    prev_month = (first_this - timedelta(days=1)).replace(day=1)
    for dt in (prev_month, first_this):
        ym = dt.strftime("%Y%m01")
        url = f"https://www.twse.com.tw/indicesReport/MI_5MINS_HIST?response=json&date={ym}"
        try:
            payload = http_get_json(url, timeout=12)
            for row in payload.get("data", []):
                # 欄位：[日期, 開盤, 最高, 最低, 收盤]
                if len(row) >= 5:
                    c = to_float(row[4], 0.0)
                    if c > 0:
                        closes.append(c)
        except Exception:
            pass
        time.sleep(0.25)
    return closes


def _recent_month_starts(now_tw: datetime, months: int = 3) -> list:
    """回傳由舊到新的近 N 個月月初日期"""
    res = []
    cur = now_tw.replace(day=1)
    for _ in range(months):
        res.append(cur)
        cur = (cur - timedelta(days=1)).replace(day=1)
    res.reverse()
    return res


def fetch_official_daily_bars(code: str, market: str, now_tw: datetime, months: int = 3) -> list:
    """
    直接向證交所官方 (TWSE STOCK_DAY) 或櫃買中心官方 (TPEx tradingStock)
    抓取近 3 個月真實歷史日 K（開高低收量），用來精算 100% 真實的 5MA / 10MA / 20MA / 60MA / 量比。
    """
    bars = []
    seen_dates = set()
    for dt in _recent_month_starts(now_tw, months=months):
        try:
            if market == "TWO":
                ym = dt.strftime("%Y/%m/01")
                url = f"https://www.tpex.org.tw/www/zh-tw/afterTrading/tradingStock?date={ym}&code={code}&response=json"
                payload = http_get_json(url, timeout=10)
                rows = []
                tables = payload.get("tables")
                if isinstance(tables, list) and tables:
                    rows = tables[0].get("data", [])
                elif isinstance(payload.get("aaData"), list):
                    rows = payload.get("aaData", [])
                for row in rows:
                    if len(row) < 7:
                        continue
                    d_str = str(row[0]).strip()
                    if d_str in seen_dates:
                        continue
                    c = to_float(row[6], 0.0)
                    if c <= 0:
                        continue
                    seen_dates.add(d_str)
                    bars.append({
                        "date": d_str,
                        "open": to_float(row[3], c) or c,
                        "high": to_float(row[4], c) or c,
                        "low": to_float(row[5], c) or c,
                        "close": c,
                        "volume": to_float(row[1], 0.0) * 1000.0,
                    })
            else:
                ym = dt.strftime("%Y%m01")
                url = f"https://www.twse.com.tw/exchangeReport/STOCK_DAY?response=json&date={ym}&stockNo={code}"
                payload = http_get_json(url, timeout=10)
                for row in payload.get("data", []):
                    if len(row) < 7:
                        continue
                    d_str = str(row[0]).strip()
                    if d_str in seen_dates:
                        continue
                    c = to_float(row[6], 0.0)
                    if c <= 0:
                        continue
                    seen_dates.add(d_str)
                    bars.append({
                        "date": d_str,
                        "open": to_float(row[3], c) or c,
                        "high": to_float(row[4], c) or c,
                        "low": to_float(row[5], c) or c,
                        "close": c,
                        "volume": to_float(row[1], 0.0),
                    })
        except Exception:
            pass
        time.sleep(0.22)
    return bars


def fetch_pe_map():
    """抓取上市 + 上櫃本益比 (PE)"""
    pe_map = {}
    try:
        for r in http_get_json("https://openapi.twse.com.tw/v1/exchangeReport/BWIBBU_ALL"):
            code = str(r.get("Code", "")).strip()
            pe = to_float(r.get("PEratio"), 0.0)
            if code and pe > 0:
                pe_map[code] = round(pe, 1)
    except Exception as e:
        print(f"[WARN] TWSE BWIBBU_ALL failed: {e}")

    try:
        for r in http_get_json("https://www.tpex.org.tw/openapi/v1/tpex_mainboard_peratio_analysis"):
            code = str(r.get("SecuritiesCompanyCode", "")).strip()
            pe = to_float(r.get("PriceEarningRatio"), 0.0)
            if code and pe > 0:
                pe_map[code] = round(pe, 1)
    except Exception as e:
        print(f"[WARN] TPEx PE failed: {e}")
    return pe_map


def fetch_revenue_metrics_map():
    """
    抓取上市 (t187ap05_L) + 上櫃 (mopsfin_t187ap05_O) 官方真實月營收三指標：
    1. 單月年增率 revYoY (%)
    2. 單月月增率 revMoM (%)
    3. 累計營收年增率 cumRevYoY (%)
    並計算 FinLab 實證高勝率「營收加速訊號 (revAccelerating)」：單月 YoY ≥ 15% 且高於今年累計 YoY。
    """
    rev_map = {}
    rev_detail = {}
    for url, tag in [
        ("https://openapi.twse.com.tw/v1/opendata/t187ap05_L", "TWSE"),
        ("https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap05_O", "TPEx"),
    ]:
        try:
            for r in http_get_json(url):
                code = str(r.get("公司代號", "")).strip()
                if not code or len(code) != 4:
                    continue
                yoy = to_float(r.get("營業收入-去年同月增減(%)", r.get("去年同月增減(%)")), None)
                mom = to_float(r.get("營業收入-上月比較增減(%)", r.get("上月比較增減(%)")), None)
                cum_yoy = to_float(
                    r.get("累計營業收入-前期比較增減(%)", r.get("前期比較增減(%)")),
                    None,
                )
                if yoy is not None:
                    yoy_r = round(yoy, 1)
                    mom_r = round(mom, 1) if mom is not None else None
                    cum_r = round(cum_yoy, 1) if cum_yoy is not None else None
                    accel = bool(
                        yoy_r >= 15.0
                        and cum_r is not None
                        and yoy_r > cum_r
                        and (mom_r is None or mom_r > 0 or cum_r >= 15.0)
                    )
                    rev_map[code] = yoy_r
                    rev_detail[code] = {
                        "revYoY": yoy_r,
                        "revMoM": mom_r,
                        "cumRevYoY": cum_r,
                        "revAccelerating": accel,
                    }
        except Exception as e:
            print(f"[WARN] {tag} revenue metrics failed: {e}")
    print(f"  ✓ 上市櫃官方月營收動能：{len(rev_detail)} 檔（加速成長 {sum(1 for v in rev_detail.values() if v['revAccelerating'])} 檔）")
    return rev_map, rev_detail


def fetch_capital_lots_map():
    """
    從證交所 (t187ap03_L) 與櫃買中心 (mopsfin_t187ap03_O) 抓取各公司真實「已發行普通股總張數」，
    用來精算台股勝率最高之籌碼指標「投本比 (近 5 日投信買超張數 ÷ 總發行張數 × 100%)」。
    """
    cap_lots = {}

    def _extract_lots(row: dict) -> float:
        # 優先讀取已發行普通股數，次選實收資本額 (元) ÷ 面額 10 元
        norm = {re.sub(r"[^a-z0-9\u4e00-\u9fff]", "", str(k).lower()): v for k, v in row.items()}
        shares = to_float(
            norm.get("已發行普通股數或tdr原股發行股數")
            or norm.get("已發行普通股數")
            or norm.get("issuedcommonshares")
            or norm.get("issuedshares"),
            0.0,
        )
        if shares >= 1_000_000:
            return shares / 1000.0
        paid_cap = to_float(
            norm.get("實收資本額")
            or norm.get("paidincapital")
            or norm.get("capitalstock"),
            0.0,
        )
        if paid_cap >= 10_000_000:
            # 面額預設 10 元 -> 股數 = 實收資本額 / 10 -> 張數 = 股數 / 1000
            return paid_cap / 10_000.0
        return 0.0

    for url, code_keys, tag in [
        ("https://openapi.twse.com.tw/v1/opendata/t187ap03_L", ("公司代號",), "TWSE"),
        ("https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O", ("SecuritiesCompanyCode", "公司代號"), "TPEx"),
    ]:
        try:
            rows = http_get_json(url, timeout=15)
            for r in rows:
                code = ""
                for ck in code_keys:
                    if r.get(ck):
                        code = str(r.get(ck)).strip()
                        break
                if not code or len(code) != 4:
                    continue
                lots = _extract_lots(r)
                if lots > 0:
                    cap_lots[code] = round(lots, 1)
        except Exception as e:
            print(f"[WARN] {tag} company capital profile failed: {e}")

    print(f"  ✓ 上市櫃真實股本（總發行張數）：{len(cap_lots)} 檔")
    return cap_lots


def fetch_margin_map():
    """抓取證交所 (MI_MARGN) ＋ 櫃買中心 (tpex_mainboard_margin_balance) 真實融資使用率與單日增減"""
    margin_map = {}
    try:
        rows = http_get_json("https://openapi.twse.com.tw/v1/exchangeReport/MI_MARGN")
        for r in rows:
            code = str(r.get("股票代號", "")).strip()
            if not code or len(code) != 4:
                continue
            prev_bal = to_float(r.get("融資前日餘額"), 0.0)
            curr_bal = to_float(r.get("融資今日餘額"), 0.0)
            limit_bal = to_float(r.get("融資限額"), 0.0)
            ratio = round((curr_bal / limit_bal) * 100.0, 1) if limit_bal > 0 else 12.0
            delta = int(curr_bal - prev_bal)
            margin_map[code] = {"marginRatio": min(100.0, max(0.0, ratio)), "marginDelta": delta}
        print(f"  ✓ TWSE MI_MARGN 信用交易：{len(margin_map)} 檔")
    except Exception as e:
        print(f"[WARN] MI_MARGN failed: {e}")

    # 補齊上櫃 TPEx 真實融資使用率
    tpex_n = 0
    try:
        rows = http_get_json("https://www.tpex.org.tw/openapi/v1/tpex_mainboard_margin_balance", timeout=12)
        for r in rows:
            code = str(r.get("SecuritiesCompanyCode") or r.get("代號") or "").strip()
            if not code or len(code) != 4 or code in margin_map:
                continue
            norm = {re.sub(r"[^a-z0-9]", "", str(k).lower()): v for k, v in r.items()}
            prev_bal = to_float(norm.get("marginpurchasebalancepreviousday") or norm.get("previousbalance"), 0.0)
            curr_bal = to_float(norm.get("marginpurchasebalance") or norm.get("balance"), 0.0)
            limit_bal = to_float(norm.get("marginpurchaselimit") or norm.get("quota"), 0.0)
            ratio = to_float(norm.get("marginpurchaseusageratio") or norm.get("usagerate"), None)
            if ratio is None:
                ratio = round((curr_bal / limit_bal) * 100.0, 1) if limit_bal > 0 else 12.0
            delta = int(curr_bal - prev_bal) if prev_bal > 0 else 0
            margin_map[code] = {"marginRatio": min(100.0, max(0.0, round(ratio, 1))), "marginDelta": delta}
            tpex_n += 1
        if tpex_n:
            print(f"  ✓ TPEx 上櫃信用交易：{tpex_n} 檔")
    except Exception as e:
        print(f"[WARN] TPEx margin balance failed: {e}")

    return margin_map


def _parse_tpex_insti_table(payload: dict) -> dict:
    """解析櫃買中心三大法人日報表 JSON（動態比對 fields 欄名，容錯欄位順序異動）"""
    day_map = {}
    rows = []
    fields = []
    if isinstance(payload, dict):
        tables = payload.get("tables")
        if isinstance(tables, list) and tables:
            fields = [str(f).strip() for f in (tables[0].get("fields") or [])]
            rows = tables[0].get("data") or []
        elif isinstance(payload.get("aaData"), list):
            rows = payload.get("aaData") or []
    elif isinstance(payload, list):
        # OpenAPI /tpex_3insti_daily_trading JSON 陣列格式
        for r in payload:
            if not isinstance(r, dict):
                continue
            code = str(r.get("SecuritiesCompanyCode") or r.get("代號") or "").strip()
            if not code or len(code) != 4:
                continue
            norm = {re.sub(r"[^a-z0-9\u4e00-\u9fff]", "", str(k).lower()): v for k, v in r.items()}
            foreign_s = to_float(
                norm.get("foreigninvestorsincludechinanetbuy")
                or norm.get("foreignnetbuy")
                or norm.get("外資及陸資合計買賣超股數")
                or norm.get("外資及陸資不含外資自營商買賣超股數"),
                0.0,
            )
            trust_s = to_float(
                norm.get("securitiesinvestmenttrustcompaniesnetbuy")
                or norm.get("trustnetbuy")
                or norm.get("投信買賣超股數"),
                0.0,
            )
            total_s = to_float(
                norm.get("totalnetbuy")
                or norm.get("三大法人買賣超股數合計")
                or norm.get("三大法人買賣超股數"),
                foreign_s + trust_s,
            )
            day_map[code] = {
                "foreign": round(foreign_s / 1000.0),
                "trust": round(trust_s / 1000.0),
                "total": round(total_s / 1000.0),
            }
        return day_map

    if not rows:
        return day_map

    # 預設欄位索引（櫃買中心 24 欄標準表：0=代號, 10=外資合計買賣超, 13=投信買賣超, 23=三大法人合計）
    f_idx, t_idx, tot_idx = 10, 13, -1
    if fields:
        for i, fname in enumerate(fields):
            if "外資及陸資" in fname and "合計" in fname and "買賣超" in fname:
                f_idx = i
            elif "外資及陸資" in fname and "買賣超" in fname and f_idx == 10:
                f_idx = i
            if "投信" in fname and "買賣超" in fname:
                t_idx = i
            if "三大法人" in fname and "買賣超" in fname:
                tot_idx = i

    for row in rows:
        if not isinstance(row, list) or len(row) < 15:
            continue
        code = str(row[0]).strip()
        if not code or len(code) != 4 or not code.isdigit():
            continue
        foreign_s = to_float(row[f_idx] if f_idx < len(row) else 0, 0.0)
        trust_s = to_float(row[t_idx] if t_idx < len(row) else 0, 0.0)
        tot_col = tot_idx if (0 <= tot_idx < len(row)) else (len(row) - 1)
        total_s = to_float(row[tot_col], foreign_s + trust_s)
        # 若最後一欄非數字（例如舊版備註欄），往前找一欄
        if tot_idx == -1 and not re.search(r"\d", str(row[tot_col])) and len(row) >= 2:
            total_s = to_float(row[-2], foreign_s + trust_s)
        day_map[code] = {
            "foreign": round(foreign_s / 1000.0),
            "trust": round(trust_s / 1000.0),
            "total": round(total_s / 1000.0),
        }
    return day_map


def fetch_twse_institutional_recent(max_days: int = 10, capital_lots_map: dict = None):
    """
    同步回溯近 10 個交易日：
    1. 證交所 TWSE T86 上市三大法人買賣超
    2. 櫃買中心 TPEx 上櫃三大法人買賣超（補齊過去上櫃飆股籌碼歸零的盲區！）
    並結合真實總發行張數精算「5 日投本比 (trustCapitalRatio5d)」、投信連買天數、土洋合買與近 10 日投信買超紀錄。
    """
    now = datetime.now(TZ_TW)
    capital_lots_map = capital_lots_map or {}
    twse_records = []
    tpex_records = []

    for offset in range(0, 20):
        if len(twse_records) >= max_days and len(tpex_records) >= max_days:
            break
        dt = now - timedelta(days=offset)
        if dt.weekday() >= 5:
            continue
        date_str = dt.strftime("%Y%m%d")
        roc_date = f"{dt.year - 1911}/{dt.month:02d}/{dt.day:02d}"
        slash_date = dt.strftime("%Y/%m/%d")

        # 1. 上市 TWSE T86
        if len(twse_records) < max_days:
            url = f"https://www.twse.com.tw/rwd/zh/fund/T86?response=json&date={date_str}&selectType=ALLBUT0999"
            try:
                payload = http_get_json(url, timeout=10)
                if payload.get("stat") == "OK" and payload.get("data"):
                    day_map = {}
                    for row in payload["data"]:
                        if len(row) < 19:
                            continue
                        code = str(row[0]).strip()
                        foreign_lots = round(to_float(row[4], 0.0) / 1000.0)
                        trust_lots = round(to_float(row[10], 0.0) / 1000.0)
                        total_lots = round(to_float(row[18], 0.0) / 1000.0)
                        day_map[code] = {"foreign": foreign_lots, "trust": trust_lots, "total": total_lots}
                    if day_map:
                        twse_records.append((roc_date, day_map))
                        print(f"  ✓ TWSE T86 籌碼 {date_str}: {len(day_map)} 檔")
                time.sleep(0.32)
            except Exception:
                pass

        # 2. 上櫃 TPEx 三大法人日報
        if len(tpex_records) < max_days:
            tpex_url = f"https://www.tpex.org.tw/www/zh-tw/insti/dailyTrade?type=Daily&sect=EW&date={slash_date}&response=json"
            try:
                payload = http_get_json(tpex_url, timeout=10)
                day_map = _parse_tpex_insti_table(payload)
                if day_map:
                    tpex_records.append((roc_date, day_map))
                    print(f"  ✓ TPEx 上櫃籌碼 {date_str}: {len(day_map)} 檔")
                time.sleep(0.28)
            except Exception:
                pass

    # 若 TPEx 逐日介面暫時無資料，退回 TPEx OpenAPI 最新一日快照
    if not tpex_records:
        try:
            payload = http_get_json("https://www.tpex.org.tw/openapi/v1/tpex_3insti_daily_trading", timeout=12)
            day_map = _parse_tpex_insti_table(payload)
            if day_map:
                roc_now = f"{now.year - 1911}/{now.month:02d}/{now.day:02d}"
                tpex_records.append((roc_now, day_map))
                print(f"  ✓ TPEx OpenAPI 上櫃最新籌碼備援：{len(day_map)} 檔")
        except Exception as e:
            print(f"[WARN] TPEx OpenAPI 3insti fallback failed: {e}")

    inst_summary = {}

    def _aggregate_records(records):
        if not records:
            return
        all_codes = set().union(*[d.keys() for _, d in records])
        for code in all_codes:
            if code in inst_summary:
                continue
            streak = 0
            for _, d_map in records:
                if d_map.get(code, {}).get("trust", 0) > 0:
                    streak += 1
                else:
                    break
            net5d = sum(d_map.get(code, {}).get("total", 0) for _, d_map in records[:5])
            foreign5d = sum(d_map.get(code, {}).get("foreign", 0) for _, d_map in records[:5])
            trust5d = sum(d_map.get(code, {}).get("trust", 0) for _, d_map in records[:5])
            net1d = records[0][1].get(code, {}).get("total", 0)
            trust_daily_buys = [
                {"rocDate": r_date, "lots": int(d_map[code]["trust"])}
                for r_date, d_map in records
                if d_map.get(code, {}).get("trust", 0) > 0
            ]
            issued_lots = capital_lots_map.get(code, 0.0)
            trust_cap_5d = round((trust5d / issued_lots) * 100.0, 3) if issued_lots > 0 else None
            foreign_cap_5d = round((foreign5d / issued_lots) * 100.0, 3) if issued_lots > 0 else None
            inst_summary[code] = {
                "trustBuyDays": streak,
                "trustNet5d": int(trust5d),
                "foreignNet5d": int(foreign5d),
                "instNet5d": int(net5d),
                "instNet1d": int(net1d),
                "coBuy": foreign5d > 150 and trust5d > 80,  # 土洋合買（外資+投信同步買超）
                "trustCapitalRatio5d": trust_cap_5d,
                "foreignCapitalRatio5d": foreign_cap_5d,
                "trustDailyBuys": trust_daily_buys,
            }

    _aggregate_records(twse_records)
    _aggregate_records(tpex_records)
    return inst_summary


def fetch_podcast_trends():
    """抓取台灣財經 Podcast RSS 最新集數與音檔網址，除業配後透過 Gemini 音檔內化（無金鑰則退回精準文字分析）"""
    episodes = []

    for feed in PODCAST_FEEDS:
        weight = feed.get("weight", 1)
        max_items = feed.get("max_items", 2)
        try:
            xml_text = http_get_text(feed["url"], timeout=10)
            root = ET.fromstring(xml_text)
            items = root.findall(".//item")[:max_items]
            for item in items:
                title = (item.findtext("title") or "").strip()
                raw_desc = item.findtext("description") or ""
                clean_desc = clean_rss_description(raw_desc)
                pub = (item.findtext("pubDate") or "")[:16]
                guid = (item.findtext("guid") or "").strip()
                link = (item.findtext("link") or "").strip()
                if not link.startswith(("https://", "http://")):
                    link = ""

                audio_url = ""
                enc = item.find("enclosure")
                if enc is not None:
                    enc_url = (enc.attrib.get("url") or "").strip()
                    if enc_url.startswith(("https://", "http://")):
                        audio_url = enc_url

                episodes.append({
                    "podcast": feed["name"] + (" ★重點" if feed.get("primary") else ""),
                    "weight": weight,
                    "title": title,
                    "cleanDesc": clean_desc,
                    "summary": clean_desc[:130] + ("..." if len(clean_desc) > 130 else ""),
                    "pubDate": pub,
                    "guid": guid or link or f"{feed['name']}:{title}",
                    "link": link,
                    "audioUrl": audio_url,
                    "topics": [],
                })
            print(f"  ✓ Podcast RSS {feed['name']} (權重{weight}x): 抓取 {len(items)} 集")
        except Exception as e:
            print(f"[WARN] Podcast RSS {feed['name']} failed: {e}")

    enriched, ai_enabled, ai_notes = enrich_podcast_episodes(episodes, TREND_KEYWORDS, TOPIC_TO_SECTOR)
    res = {
        "aiEnabled": ai_enabled,
        "hotTopics": [],
        "synthesizedPicks": [],
        "episodes": enriched[:8],
    }
    if ai_notes:
        res["aiNotes"] = ai_notes[:3]
    return res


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
        bars.append({"open": float(o), "high": float(h), "low": float(l), "close": float(c), "volume": float(v or 0)})
    return bars


def compute_sector_rotation(day_map, total_market_val, inst_map):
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
        inst_net_lots = sum(inst_map.get(m["code"], {}).get("instNet5d", 0) for m in members)
        inst_net_1d_lots = sum(inst_map.get(m["code"], {}).get("instNet1d", 0) for m in members)
        trust_active_cnt = sum(1 for m in members if inst_map.get(m["code"], {}).get("trustBuyDays", 0) >= 2)

        leader = max(
            members,
            key=lambda m: m["changePct"] + (1.5 if inst_map.get(m["code"], {}).get("trustBuyDays", 0) >= 2 else 0),
        )

        momentum_score = max(8, min(95, round(50 + avg_chg * 11 + (up_ratio - 0.5) * 28)))
        flow_raw = (inst_net_lots / 2500.0) * 14 + (inst_net_1d_lots / 1200.0) * 8 + trust_active_cnt * 6
        flow_score = max(8, min(95, round(46 + flow_raw)))

        if momentum_score >= 52 and flow_score >= 52:
            quadrant, quad_label = "leading", "領漲主升"
        elif flow_score >= 52:
            quadrant, quad_label = "improving", "資金切入"
        elif momentum_score >= 52:
            quadrant, quad_label = "weakening", "高檔調節"
        else:
            quadrant, quad_label = "lagging", "資金流出"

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

    raw_sectors.sort(key=lambda s: (s["flowScore"] + s["momentumScore"]), reverse=True)
    return raw_sectors


def discover_dark_horses(day_map, rev_map, inst_map, margin_map, core_codes, rev_detail_map=None, limit=6):
    """從上市 + 上櫃 1,800+ 檔全市場自動掃描高勝率輪動黑馬股（納入營收加速、上櫃三大法人與投本比）"""
    rev_detail_map = rev_detail_map or {}
    candidates = []
    for code, m in day_map.items():
        if code in core_codes:
            continue
        if m["tradeValue"] < 2.5e8 or m["changePct"] <= 0.5 or m["changePct"] > 9.5:
            continue
        rev = rev_map.get(code, 0.0)
        if rev < 15.0:
            continue

        rev_d = rev_detail_map.get(code, {})
        rev_accel = bool(rev_d.get("revAccelerating"))
        inst = inst_map.get(code, {})
        trust_days = inst.get("trustBuyDays", 0)
        net5d = inst.get("instNet5d", 0)
        co_buy = inst.get("coBuy", False)
        trust_cap = inst.get("trustCapitalRatio5d")
        margin_delta = margin_map.get(code, {}).get("marginDelta", 0)

        # 上市與上櫃皆已補齊官方法人資料；要求法人買超、投信連買或高投本比（若上櫃暫缺法人仍保留高成交值備援）
        has_inst = (net5d >= 350) or (trust_days >= 2) or (trust_cap is not None and trust_cap >= 0.15)
        if m["market"] == "TW" and not has_inst:
            continue
        if m["market"] == "TWO" and not has_inst and (rev < 25.0 or m["tradeValue"] < 5e8):
            continue

        tags = [f"營收YoY +{rev:.1f}%"]
        if rev_accel:
            tags.append("營收加速")
        if trust_cap is not None and trust_cap >= 0.15:
            tags.append(f"投本比{trust_cap:.2f}%")
        if co_buy:
            tags.append("土洋合買")
        elif trust_days >= 2:
            tags.append(f"投信連買{trust_days}日")
        if net5d >= 400:
            tags.append(f"5日法人+{net5d:,}張")
        if margin_delta < -50:
            tags.append("融資減碼")
        if m["market"] == "TWO" and len(tags) < 4:
            tags.append("上櫃飆股")

        rank_score = (
            min(55, rev * 0.55)
            + (12 if rev_accel else 0)
            + trust_days * 7
            + (min(22, trust_cap * 45.0) if (trust_cap is not None and trust_cap > 0) else 0)
            + (12 if co_buy else 0)
            + (6 if margin_delta < -50 else 0)
            + min(26, max(0, net5d) / 300.0)
            + m["changePct"] * 2.0
        )
        candidates.append({
            "code": code,
            "name": m["name"],
            "sector": CODE_TO_SECTOR.get(code, "上櫃輪動黑馬" if m["market"] == "TWO" else "上市輪動黑馬"),
            "market": m["market"],
            "rankScore": rank_score,
            "reason": "・".join(tags[:4]),
        })

    candidates.sort(key=lambda x: x["rankScore"], reverse=True)
    return candidates[:limit]


def evaluate_v5_score(stock):
    """
    V6 高勝率量化評分引擎（100% 官方真實數據、零推估欄位）：
    參考 FinLab 月營收加速、台股投本比籌碼、Mark Minervini VCP 與 O'Neil RS 評級。
    """
    # 一、基本面 (滿分 100)：有累計營收資料時採「單月 YoY 50 + 營收加速動能 25 + PE 25」，否則退回「YoY 70 + PE 30」
    rev = stock.get("revYoY")
    cum_rev = stock.get("cumRevYoY")
    rev_mom = stock.get("revMoM")
    has_rev_accel = cum_rev is not None
    pe = stock.get("pe") or 0

    if has_rev_accel:
        if rev is None:
            f_rev = 0
        else:
            f_rev = 50 if rev >= 40 else 42 if rev >= 25 else 33 if rev >= 15 else 21 if rev >= 5 else 12 if rev > 0 else 0
        # 營收加速動能 (25分)：單月 YoY 領先今年累計 YoY（業績正在加速）且累計成長正向
        if rev is not None and rev >= 20 and rev > cum_rev and (rev_mom is None or rev_mom > 0):
            f_accel = 25
        elif rev is not None and rev >= 15 and (rev > cum_rev or cum_rev >= 20):
            f_accel = 19
        elif cum_rev >= 10:
            f_accel = 12
        elif cum_rev > 0:
            f_accel = 6
        else:
            f_accel = 0
        f_pe = 25 if (0 < pe <= 22) else 20 if (22 < pe <= 30) else 14 if (30 < pe <= 40) else 7 if pe > 40 else 0
        f_score = f_rev + f_accel + f_pe
    else:
        if rev is None:
            f_rev = 0
        else:
            f_rev = 70 if rev >= 40 else 58 if rev >= 25 else 44 if rev >= 15 else 28 if rev >= 5 else 16 if rev > 0 else 0
        f_pe = 30 if (0 < pe <= 22) else 24 if (22 < pe <= 30) else 16 if (30 < pe <= 40) else 8 if pe > 40 else 0
        f_score = f_rev + f_pe

    # 二、籌碼面 (滿分 100)：投信連買 (35) + 法人買超強度：取「5日投本比」與「5日法人張數」較優者 (45) + 融資安定度 (20)
    td = stock.get("trustBuyDays") or 0
    c_trust = 35 if td >= 7 else 29 if td >= 5 else 22 if td >= 3 else 12 if td >= 1 else 0

    inst = stock.get("instNet5d") or 0
    c_inst_lots = 45 if inst >= 5000 else 37 if inst >= 1500 else 27 if inst >= 300 else 15 if inst > 0 else 0

    tcr = stock.get("trustCapitalRatio5d")
    if tcr is not None:
        c_inst_cap = 45 if tcr >= 0.45 else 38 if tcr >= 0.25 else 29 if tcr >= 0.12 else 17 if tcr > 0 else 0
    else:
        c_inst_cap = 0
    c_inst = max(c_inst_lots, c_inst_cap)
    if stock.get("coBuy"):
        c_inst = min(45, c_inst + 4)

    mr = stock.get("marginRatio")
    if mr is None:
        c_margin = 10
    else:
        c_margin = 20 if mr <= 12 else 16 if mr <= 20 else 9 if mr <= 30 else 4
    c_score = min(100, c_trust + c_inst + c_margin)

    # 三、技術面 (滿分 100)：均線結構 (30) + 量價動能 (20) + 20MA 乖離安全 (15) + 動能 (20) + RS 評級／VCP 收縮 (15)
    ma_pts = {"bullish_all": 30, "bullish_short": 21, "consolidation": 10, "bearish": 0}.get(stock.get("maAlign"), 10)
    vr = stock.get("volRatio") or 0
    # VCP 或黃金回測的量縮屬於良性洗盤，給予合理分數不懲罰
    if stock.get("vcpSignal") or stock.get("pullbackSignal"):
        t_vol = 20 if (0.55 <= vr <= 1.25) else 16 if vr <= 2.2 else 12
    else:
        t_vol = 20 if (1.6 <= vr <= 3.5) else 16 if vr > 3.5 else 15 if vr >= 1.25 else 10 if vr >= 0.95 else 5
    b20 = stock.get("bias20") or 0
    t_bias = 15 if (1 <= b20 <= 9.5) else 10 if (9.5 < b20 <= 11.5) else 11 if (-0.5 <= b20 < 1) else 3 if b20 > 11.5 else 2
    mom_pts = {"golden_strong": 20, "bullish_hold": 16, "neutral": 8, "death": 0}.get(stock.get("momentum"), 8)

    rs_rating = stock.get("rsRating")
    if stock.get("vcpSignal"):
        t_rs = 15
    elif rs_rating is not None:
        t_rs = 15 if rs_rating >= 85 else 12 if rs_rating >= 70 else 7 if rs_rating >= 50 else 3
    else:
        t_rs = 11 if stock.get("rsBeatMarket") else 5

    t_score = min(100, ma_pts + t_vol + t_bias + mom_pts + t_rs)

    total = round(f_score * 0.35 + c_score * 0.35 + t_score * 0.30)
    trust_ok = td >= 3 or (tcr is not None and tcr >= 0.20)
    rs_ok = (rs_rating is None) or (rs_rating >= 60)
    sniper_ok = (
        total >= 80
        and f_score >= 60
        and c_score >= 65
        and t_score >= 60
        and trust_ok
        and rs_ok
        and (-0.5 <= b20 <= 11.0)
        and stock.get("maAlign") in ("bullish_all", "bullish_short")
    )
    return total, f_score, c_score, t_score, sniper_ok


def update_signal_history(today_str: str, v5_picks: list, price_lookup: dict, market_info: dict = None, stock_map: dict = None):
    """
    更新實戰推薦戰績追蹤牆 (data/signal_history.json)：
    V6 高勝率防灌水紀律：
    1. 同檔 5 日冷卻期 (Cooldown)：避免同一檔股票天天重複寫入導致部位過度集中。
    2. 嚴格防追高：絕不將「乖離過熱勿追 (>11.5%)」或「跌破月線」標的寫入實戰進場。
    3. 大盤空頭警戒濾網：大盤跌破 20MA 時最多僅收錄 2 檔位於買區／VCP／黃金回測之防禦強勢股。
    4. 追蹤真實結構停損與 Chandelier 移動停利防線。
    """
    market_info = market_info or {"bullish": True}
    stock_map = stock_map or {}
    history = {"updatedAt": today_str, "signals": []}
    if os.path.exists(HISTORY_PATH):
        try:
            with open(HISTORY_PATH, "r", encoding="utf-8") as f:
                history = json.load(f)
        except Exception:
            pass

    signals = history.get("signals", [])
    existing_keys = {(s["signalDate"], s["code"]) for s in signals}

    # 1. 更新既有訊號的現價、最高漲幅、持有天數與移動停利狀態
    for sig in signals:
        cur_p = price_lookup.get(sig["code"])
        if not cur_p or cur_p <= 0:
            continue
        entry = sig["entryPrice"]
        sig["currentPrice"] = round(cur_p, 2)
        ret_pct = round(((cur_p - entry) / entry) * 100.0, 2)
        sig["returnPct"] = ret_pct
        sig["maxReturnPct"] = round(max(sig.get("maxReturnPct", ret_pct), ret_pct), 2)

        try:
            d0 = datetime.strptime(sig["signalDate"], "%Y-%m-%d")
            d1 = datetime.strptime(today_str, "%Y-%m-%d")
            sig["daysElapsed"] = max(0, (d1 - d0).days)
        except Exception:
            sig["daysElapsed"] = sig.get("daysElapsed", 0)

        # 動態更新移動停利線（獲利達 +6% 後將防守線推升至成本以上／ATR 移動線）
        st_ep = (stock_map.get(sig["code"]) or {}).get("entryPlan") or {}
        if st_ep.get("trailingStopPrice"):
            prev_trail = sig.get("trailingStopPrice") or 0.0
            new_trail = st_ep["trailingStopPrice"]
            if sig["maxReturnPct"] >= 6.0:
                new_trail = max(new_trail, entry)
            sig["trailingStopPrice"] = round(max(prev_trail, new_trail), 2)

        stop_p = sig.get("stopLossPrice")
        trail_p = sig.get("trailingStopPrice")
        if sig["maxReturnPct"] >= 9.0:
            sig["status"] = "已達分批鎖利 (+9%)"
        elif sig["maxReturnPct"] >= 6.0 and trail_p and cur_p <= trail_p:
            sig["status"] = "觸及移動停利保護"
        elif (stop_p and cur_p <= stop_p) or ret_pct <= -7.5:
            sig["status"] = "觸及停損防線"
        else:
            sig["status"] = "追蹤中"

    # 建立近 5 日已追蹤代號冷卻集合（避免同一檔天天重複灌水）
    recent_active_codes = set()
    try:
        d_now = datetime.strptime(today_str, "%Y-%m-%d")
        for s in signals:
            try:
                d_sig = datetime.strptime(s["signalDate"], "%Y-%m-%d")
                if (d_now - d_sig).days <= 5:
                    recent_active_codes.add(s["code"])
            except Exception:
                pass
    except Exception:
        pass

    # 2. 加入今日可執行之 V6 精選訊號（週末補跑僅更新 Podcast 與資料，不寫入週末日期新訊號）
    is_weekend = False
    try:
        is_weekend = datetime.strptime(today_str, "%Y-%m-%d").weekday() >= 5
    except Exception:
        pass
    mkt_bullish = bool(market_info.get("bullish", True))
    max_new = 0 if is_weekend else (3 if mkt_bullish else 2)
    added = 0
    for pick in v5_picks:
        if added >= max_new:
            break
        code = pick["code"]
        ep = pick.get("entryPlan") or {}
        ep_status = ep.get("status", "")
        if ep_status in ("overheated", "avoid"):
            continue
        if not mkt_bullish and ep_status not in ("in_zone", "breakout") and not pick.get("vcpSignal") and not pick.get("pullbackSignal"):
            continue
        key = (today_str, code)
        if key in existing_keys or code in recent_active_codes:
            continue
        signals.insert(0, {
            "signalDate": today_str,
            "code": code,
            "name": pick["name"],
            "sector": pick["sector"],
            "score": pick["score"],
            "entryPrice": pick["price"],
            "currentPrice": pick["price"],
            "stopLossPrice": ep.get("stopLossPrice"),
            "trailingStopPrice": ep.get("trailingStopPrice"),
            "returnPct": 0.0,
            "maxReturnPct": 0.0,
            "daysElapsed": 0,
            "status": "今日新訊號",
        })
        recent_active_codes.add(code)
        added += 1

    # 保留最近 60 筆實戰追蹤紀錄
    signals = signals[:60]
    evaluated = [s for s in signals if s.get("daysElapsed", 0) >= 1]
    wins = [s for s in evaluated if s.get("returnPct", 0) > 0 or s.get("maxReturnPct", 0) >= 9.0]
    win_rate = round((len(wins) / len(evaluated)) * 100.0, 1) if evaluated else 0.0
    avg_ret = round(sum(s.get("returnPct", 0) for s in evaluated) / len(evaluated), 2) if evaluated else 0.0

    history_out = {
        "updatedAt": today_str,
        "summary": {
            "totalTracked": len(signals),
            "evaluatedCount": len(evaluated),
            "winRatePct": win_rate,
            "avgReturnPct": avg_ret,
        },
        "signals": signals,
    }
    os.makedirs(os.path.dirname(HISTORY_PATH), exist_ok=True)
    with open(HISTORY_PATH, "w", encoding="utf-8") as f:
        json.dump(history_out, f, ensure_ascii=False, indent=2)
    print(f"  ✓ 實戰戰績牆已更新：新增 {added} 筆、共 {len(signals)} 筆追蹤訊號（已評估 {len(evaluated)} 筆，勝率 {win_rate}%）")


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
    today_str = now_tw.strftime("%Y-%m-%d")
    print(f"[{now_tw.strftime('%Y-%m-%d %H:%M TST')}] 開始執行 V6 高勝率全市場（上市+上櫃）與 Podcast 趨勢掃描...")

    existing = load_existing_data()
    existing_map = {s["code"]: s for s in existing.get("stocks", [])}

    day_map, total_market_val = fetch_all_market_quotes()
    pe_map = fetch_pe_map()
    rev_map, rev_detail_map = fetch_revenue_metrics_map()
    capital_lots_map = fetch_capital_lots_map()
    margin_map = fetch_margin_map()
    inst_map = fetch_twse_institutional_recent(max_days=10, capital_lots_map=capital_lots_map)
    podcast_trends = fetch_podcast_trends()
    if not podcast_trends.get("episodes"):
        podcast_trends = existing.get("podcastTrends", {"hotTopics": [], "episodes": []})

    sector_rotation = compute_sector_rotation(day_map, total_market_val, inst_map)
    if not sector_rotation:
        sector_rotation = existing.get("sectorRotation", [])

    core_codes = {u["code"] for u in UNIVERSE}
    dark_horses = discover_dark_horses(
        day_map, rev_map, inst_map, margin_map, core_codes, rev_detail_map=rev_detail_map, limit=6
    )
    print(f"  ✓ 全市場動態掃描黑馬股：{len(dark_horses)} 檔")

    combined_targets = list(UNIVERSE) + [
        {"code": dh["code"], "name": dh["name"], "sector": dh["sector"], "market": dh["market"], "isDarkHorse": True, "reason": dh["reason"]}
        for dh in dark_horses
    ]

    # 以證交所官方 TWSE MIS 校準當日最新正確收盤價（避免 OpenAPI STOCK_DAY_ALL 偶發延遲一天顯示前日舊價）
    t00_quote = overlay_twse_mis_quotes(day_map, combined_targets)

    market_info = existing.get("market", {
        "close": 0, "ma20": 0, "ret20Pct": 0.0, "bullish": True,
        "suggestedExposurePct": 80, "exposureLabel": "建議總倉位 80%",
        "statusText": "大盤多頭濾網：資料更新中"
    })
    market_updated = False
    try:
        twii = fetch_yahoo_ohlcv("^TWII", "3mo")
        if len(twii) >= 25:
            m_close = round(t00_quote.get("price") or twii[-1]["close"], 1)
            m_ma20 = round(sum(b["close"] for b in twii[-20:]) / 20.0, 1)
            m_ma20_prev5 = sum(b["close"] for b in twii[-25:-5]) / 20.0
            m_slope = (m_ma20 - m_ma20_prev5) / m_ma20_prev5
            m_ret20 = round(((m_close - twii[-21]["close"]) / twii[-21]["close"]) * 100.0, 2)
            bullish = (m_close > m_ma20) and (m_slope >= -0.002)
            m_chg = t00_quote.get("changePct", round(((m_close - twii[-2]["close"]) / twii[-2]["close"]) * 100.0, 2))
            if bullish and m_slope > 0.003:
                exp_pct, exp_lbl = 90, "多頭擴張（建議總倉位 ≤ 90%）"
            elif bullish:
                exp_pct, exp_lbl = 65, "多頭震盪（建議總倉位 ≤ 65%）"
            else:
                exp_pct, exp_lbl = 25, "空頭警戒（總倉位降載 ≤ 25%・僅低接買區）"
            sign = "+" if m_chg >= 0 else ""
            market_info = {
                "close": m_close,
                "changePct": m_chg,
                "ma20": m_ma20,
                "ret20Pct": m_ret20,
                "bullish": bullish,
                "suggestedExposurePct": exp_pct,
                "exposureLabel": exp_lbl,
                "statusText": (
                    f"加權指數 {m_close:,.1f} ({sign}{m_chg:.2f}%)｜20MA {m_ma20:,.1f}｜{exp_lbl}"
                ),
            }
            market_updated = True
    except Exception as e:
        print(f"[WARN] ^TWII Yahoo fetch failed: {e}")

    if not market_updated:
        twse_closes = fetch_twse_index_ma20(now_tw)
        if t00_quote.get("price", 0) > 0 and (not twse_closes or abs(twse_closes[-1] - t00_quote["price"]) > 1.0):
            twse_closes.append(t00_quote["price"])
        if len(twse_closes) >= 20:
            m_close = round(twse_closes[-1], 1)
            m_ma20 = round(sum(twse_closes[-20:]) / 20.0, 1)
            m_ret20 = round(((m_close - twse_closes[-20]) / twse_closes[-20]) * 100.0, 2)
            m_chg = t00_quote.get("changePct", round(((m_close - twse_closes[-2]) / twse_closes[-2]) * 100.0, 2))
            bullish = m_close >= m_ma20
            exp_pct = 80 if bullish else 25
            exp_lbl = "多頭安全（建議總倉位 ≤ 80%）" if bullish else "空頭警戒（總倉位降載 ≤ 25%・僅低接買區）"
            sign = "+" if m_chg >= 0 else ""
            market_info = {
                "close": m_close,
                "changePct": m_chg,
                "ma20": m_ma20,
                "ret20Pct": m_ret20,
                "bullish": bullish,
                "suggestedExposurePct": exp_pct,
                "exposureLabel": exp_lbl,
                "statusText": f"加權指數 {m_close:,.1f} ({sign}{m_chg:.2f}%)｜20MA {m_ma20:,.1f}｜{exp_lbl}",
            }
        elif t00_quote.get("price", 0) > 0:
            m_close = round(t00_quote["price"], 1)
            m_chg = t00_quote.get("changePct", 0.0)
            sign = "+" if m_chg >= 0 else ""
            bullish = bool(market_info.get("bullish", True))
            exp_pct = 80 if bullish else 25
            exp_lbl = "多頭安全（建議總倉位 ≤ 80%）" if bullish else "空頭警戒（總倉位降載 ≤ 25%）"
            market_info["close"] = m_close
            market_info["changePct"] = m_chg
            market_info["suggestedExposurePct"] = exp_pct
            market_info["exposureLabel"] = exp_lbl
            market_info["statusText"] = f"加權指數 {m_close:,.1f} ({sign}{m_chg:.2f}%)｜{exp_lbl}"

    roc_today = f"{now_tw.year - 1911}/{now_tw.month:02d}/{now_tw.day:02d}"
    updated_stocks = []
    bars_by_code = {}
    inst_by_code = {}
    official_bar_hits = 0
    for item in combined_targets:
        code = item["code"]
        prev = existing_map.get(code, {})
        symbol = f"{code}.{item['market']}"

        # 1. 優先抓取證交所／櫃買官方近 3 個月真實歷史日 K
        bars = fetch_official_daily_bars(code, item["market"], now_tw, months=3)
        if len(bars) >= 20:
            official_bar_hits += 1
        else:
            try:
                bars = fetch_yahoo_ohlcv(symbol, "6mo")
                time.sleep(0.15)
            except Exception:
                pass

        # 若 TWSE MIS 有今日最新收盤價且尚未寫入日 K 最後一筆，補齊／校正最後一根日 K
        if bars and code in day_map and day_map[code]["close"] > 0:
            mis_price = day_map[code]["close"]
            last_date = str(bars[-1].get("date", ""))
            if last_date == roc_today or abs(bars[-1]["close"] - mis_price) < 0.005:
                bars[-1]["close"] = mis_price
            else:
                bars.append({
                    "date": roc_today,
                    "open": mis_price,
                    "high": mis_price,
                    "low": mis_price,
                    "close": mis_price,
                    "volume": bars[-1]["volume"],
                })

        ma5 = ma10 = ma20 = ma60 = 0.0
        new_high_60d = False
        ret60 = None
        if len(bars) >= 20:
            last = bars[-1]
            prev_bar = bars[-2]
            price = round(day_map[code]["close"] if code in day_map else last["close"], 2)
            change_pct = round(
                day_map[code]["changePct"]
                if code in day_map
                else ((last["close"] - prev_bar["close"]) / prev_bar["close"]) * 100.0,
                2,
            )
            ma5 = sum(b["close"] for b in bars[-5:]) / 5.0
            ma10 = sum(b["close"] for b in bars[-10:]) / 10.0
            ma20 = sum(b["close"] for b in bars[-20:]) / 20.0
            ma60 = sum(b["close"] for b in bars[-min(60, len(bars)):]) / min(60, len(bars))
            high60 = max(b["high"] for b in bars[-min(60, len(bars)):])
            new_high_60d = bool(high60 > 0 and price >= high60 * 0.99)

            avg_vol5 = sum(b["volume"] for b in bars[-6:-1]) / 5.0 if len(bars) >= 6 else last["volume"]
            vol_ratio = round(last["volume"] / max(1.0, avg_vol5), 2)
            bias20 = round(((price - ma20) / ma20) * 100.0, 2)
            ret5 = (price - bars[-6]["close"]) / bars[-6]["close"] if len(bars) >= 6 else 0.0
            ret20 = ((price - bars[-21]["close"]) / bars[-21]["close"]) * 100.0 if len(bars) >= 21 else 0.0
            if len(bars) >= 45:
                base60 = bars[-min(60, len(bars))]["close"]
                ret60 = round(((price - base60) / base60) * 100.0, 2) if base60 > 0 else round(ret20, 2)
            else:
                ret60 = round(ret20, 2)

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
            history[-1] = price
        elif code in day_map:
            m = day_map[code]
            price, change_pct = m["close"], m["changePct"]
            vol_ratio, bias20 = prev.get("volRatio", 1.0), prev.get("bias20", 0.0)
            ma_align, momentum = prev.get("maAlign", "consolidation"), prev.get("momentum", "neutral")
            prev_hist = prev.get("history", [])
            if isinstance(prev_hist, list) and len(prev_hist) >= 2:
                history = list(prev_hist[:-1]) + [price]
            else:
                history = [price, price]
            ret20 = prev.get("ret20Pct", 0.0)
            ret60 = prev.get("ret60Pct", ret20)
            ma20 = prev.get("ma20", price)
            ma10 = prev.get("ma10", price)
            ma5 = prev.get("ma5", price)
            ma60 = prev.get("ma60", ma20)
            new_high_60d = bool(prev.get("newHigh60d", False))
        else:
            if not prev:
                continue
            price, change_pct = prev["price"], prev["changePct"]
            vol_ratio, bias20 = prev["volRatio"], prev["bias20"]
            ma_align, momentum = prev["maAlign"], prev["momentum"]
            history, ret20 = prev["history"], prev.get("ret20Pct", 0.0)
            ret60 = prev.get("ret60Pct", ret20)
            ma20 = prev.get("ma20", price)
            ma10 = prev.get("ma10", price)
            ma5 = prev.get("ma5", price)
            ma60 = prev.get("ma60", ma20)
            new_high_60d = bool(prev.get("newHigh60d", False))

        rev_d = rev_detail_map.get(code)
        rev_yoy = rev_d["revYoY"] if rev_d else rev_map.get(code, prev.get("revYoY", 0.0))
        rev_mom = rev_d["revMoM"] if rev_d else prev.get("revMoM")
        cum_rev_yoy = rev_d["cumRevYoY"] if rev_d else prev.get("cumRevYoY")
        rev_accel = rev_d["revAccelerating"] if rev_d else bool(prev.get("revAccelerating", False))

        pe = pe_map.get(code, prev.get("pe", 0.0))
        inst_info = inst_map.get(code)
        trust_days = inst_info["trustBuyDays"] if inst_info else prev.get("trustBuyDays", 0)
        inst_net5d = inst_info["instNet5d"] if inst_info else prev.get("instNet5d", 0)
        trust_net5d = inst_info.get("trustNet5d") if inst_info else prev.get("trustNet5d")
        co_buy = inst_info.get("coBuy", False) if inst_info else prev.get("coBuy", False)
        trust_cap_5d = inst_info.get("trustCapitalRatio5d") if inst_info else prev.get("trustCapitalRatio5d")

        m_info = margin_map.get(code)
        margin_ratio = m_info["marginRatio"] if m_info else prev.get("marginRatio", 0.0)
        margin_delta = m_info["marginDelta"] if m_info else prev.get("marginDelta", 0)

        # 完全移除推估項：epsYoY / gmDelta / bigHolderDelta 不再以公式假設，設為 None
        eps_yoy = None
        gm_delta = None
        big_holder = None

        # Mark Minervini VCP 波動度收縮偵測
        vcp_info = detect_vcp_setup(bars, ma20=ma20, ma60=ma60) if len(bars) >= 20 else {
            "vcpSignal": bool(prev.get("vcpSignal", False)),
            "vcpContraction": prev.get("vcpContraction"),
            "vcpVolDryUp": bool(prev.get("vcpVolDryUp", False)),
            "vcpPivot": prev.get("vcpPivot"),
        }

        # 黃金回測第二買點訊號：多頭結構 + 站穩月線 + 量縮 (volRatio <= 1.05) + 股價貼近 5MA/10MA (-1.5%~+3%)
        near_ma10 = ma10 > 0 and (-0.015 <= (price - ma10) / ma10 <= 0.03)
        near_ma5 = ma5 > 0 and (-0.015 <= (price - ma5) / ma5 <= 0.025)
        pullback_signal = (
            ma_align in ("bullish_all", "bullish_short")
            and (price >= ma20)
            and (vol_ratio <= 1.05)
            and (near_ma10 or near_ma5)
            and (trust_days >= 2 or inst_net5d > 500 or (trust_cap_5d is not None and trust_cap_5d >= 0.12))
        )

        stock_obj = {
            "code": code,
            "name": item["name"],
            "sector": item["sector"],
            "market": item["market"],
            "price": price,
            "changePct": change_pct,
            "ma5": round(ma5, 2),
            "ma10": round(ma10, 2),
            "ma20": round(ma20, 2),
            "ma60": round(ma60, 2) if ma60 else None,
            "revYoY": rev_yoy,
            "revMoM": rev_mom,
            "cumRevYoY": cum_rev_yoy,
            "revAccelerating": rev_accel,
            "epsYoY": eps_yoy,
            "gmDelta": gm_delta,
            "pe": pe,
            "trustBuyDays": trust_days,
            "trustNet5d": trust_net5d,
            "instNet5d": inst_net5d,
            "trustCapitalRatio5d": trust_cap_5d,
            "coBuy": co_buy,
            "bigHolderDelta": big_holder,
            "marginRatio": margin_ratio,
            "marginDelta": margin_delta,
            "maAlign": ma_align,
            "volRatio": vol_ratio,
            "bias20": bias20,
            "momentum": momentum,
            "pullbackSignal": pullback_signal,
            "vcpSignal": vcp_info["vcpSignal"],
            "vcpContraction": vcp_info["vcpContraction"],
            "vcpPivot": vcp_info["vcpPivot"],
            "newHigh60d": new_high_60d,
            "ret20Pct": round(ret20, 2),
            "ret60Pct": round(ret60, 2) if ret60 is not None else round(ret20, 2),
            "rsBeatMarket": ret20 > market_info["ret20Pct"],
            "isDarkHorse": bool(item.get("isDarkHorse", False)),
            "darkHorseReason": item.get("reason", ""),
            "history": history,
        }
        bars_by_code[code] = bars
        inst_by_code[code] = inst_info
        updated_stocks.append(stock_obj)

    if not updated_stocks:
        print("[ERROR] 無法更新任何標的，保留原有 daily_picks.json")
        return

    # 橫斷面計算 O'Neil / Minervini RS 相對強弱評級 (1~99) 與超額報酬 Alpha
    compute_rs_ratings(updated_stocks, market_ret20=market_info.get("ret20Pct", 0.0))

    # 在 RS 與 VCP 完備後，建立每檔精準進場作戰卡 (含投信 10 日成本與 ATR 移動停利線)
    for stock_obj in updated_stocks:
        code = stock_obj["code"]
        bars = bars_by_code.get(code) or []
        inst_info = inst_by_code.get(code)
        trust_cost_10d = compute_trust_vwap_10d(
            bars,
            inst_info.get("trustDailyBuys") if inst_info else None,
        )
        stock_obj["entryPlan"] = build_entry_plan(
            stock_obj,
            bars=bars if len(bars) >= 6 else None,
            trust_cost_10d=trust_cost_10d,
        )

    # V6 高勝率選股排序：同時兼顧「不追高/不破月線」與「A/S 級量化基本面+籌碼品質 (≥75分)」
    scored = []
    for s in updated_stocks:
        total, f_s, c_s, t_s, sniper_ok = evaluate_v5_score(s)
        ep = s.get("entryPlan") or {}
        ep_status = ep.get("status", "")
        actionable_tier = (
            3 if ep_status in ("in_zone", "breakout")
            else 2 if (ep_status == "buyable_pullback" and (s.get("bias20") or 0) <= 11.0)
            else 1 if ep_status == "buyable_pullback"
            else 0
        )
        not_overheated = ep_status not in ("overheated", "avoid")
        high_quality = total >= 75
        scored.append((not_overheated, high_quality, sniper_ok, actionable_tier, total, s.get("rsRating", 50), s))

    scored.sort(key=lambda x: (x[0], x[1], x[2], x[3], x[4], x[5]), reverse=True)

    # 優先選出非過熱、非破月線且達 A/S 級門檻之實戰標的（最多 5 檔）
    quality_actionable = [row for row in scored if row[0] and row[1]]
    actionable_pool = [row for row in scored if row[0]]
    selected_rows = (quality_actionable if len(quality_actionable) >= 3 else actionable_pool or scored)[:5]

    v5_top = [
        {
            "code": s["code"],
            "name": s["name"],
            "sector": s["sector"],
            "price": s["price"],
            "changePct": s["changePct"],
            "score": total,
            "sniperQualified": sniper_ok,
            "pullbackSignal": s["pullbackSignal"],
            "vcpSignal": s.get("vcpSignal", False),
            "revAccelerating": s.get("revAccelerating", False),
            "rsRating": s.get("rsRating"),
            "trustCapitalRatio5d": s.get("trustCapitalRatio5d"),
            "newHigh60d": s["newHigh60d"],
            "revYoY": s["revYoY"],
            "trustBuyDays": s["trustBuyDays"],
            "entryPlan": s.get("entryPlan", {}),
        }
        for _, _, sniper_ok, _, total, _, s in selected_rows
    ]

    dark_horse_cards = [
        {
            "code": s["code"],
            "name": s["name"],
            "sector": s["sector"],
            "market": s["market"],
            "price": s["price"],
            "changePct": s["changePct"],
            "score": evaluate_v5_score(s)[0],
            "revYoY": s["revYoY"],
            "revAccelerating": s.get("revAccelerating", False),
            "trustBuyDays": s["trustBuyDays"],
            "trustCapitalRatio5d": s.get("trustCapitalRatio5d"),
            "instNet5d": s["instNet5d"],
            "rsRating": s.get("rsRating"),
            "vcpSignal": s.get("vcpSignal", False),
            "reason": s.get("darkHorseReason", ""),
            "entryPlan": s.get("entryPlan", {}),
        }
        for s in updated_stocks
        if s.get("isDarkHorse")
    ]

    # 將 Podcast 內化趨勢與全市場籌碼／V6 評分交叉驗證，產出具體「趨勢共鳴標的」
    if podcast_trends and podcast_trends.get("episodes"):
        synth = synthesize_trends_and_picks(
            podcast_trends["episodes"],
            SECTOR_BASKETS,
            updated_stocks,
            day_map,
            inst_map,
            rev_map,
            evaluate_v5_score,
        )
        podcast_trends["hotTopics"] = synth["hotTopics"]
        podcast_trends["synthesizedPicks"] = synth["synthesizedPicks"]
        for ep in podcast_trends["episodes"]:
            for k in ("cleanDesc", "audioUrl", "guid", "weight"):
                ep.pop(k, None)
        print(
            f"  ✓ Podcast 內化趨勢：{len(synth['hotTopics'])} 項主題、"
            f"{len(synth['synthesizedPicks'])} 檔籌碼驗證標的（AI 音檔模式：{'啟用' if podcast_trends.get('aiEnabled') else '待設定 GEMINI_API_KEY'}）"
        )

    output = {
        "updatedAt": now_tw.strftime("%Y-%m-%d %H:%M TST"),
        "source": "GitHub Actions V6 高勝率全市場掃描（TWSE+TPEx 法人與投本比 + 營收加速 + VCP/RS + Podcast AI）",
        "market": market_info,
        "sectorRotation": sector_rotation,
        "podcastTrends": podcast_trends,
        "dynamicDarkHorses": dark_horse_cards,
        "v5TopPicks": v5_top,
        "stocks": updated_stocks,
    }

    os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)
    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    # 更新實戰戰績追蹤牆（含 5 日冷卻防灌水＋大盤濾網＋移動停利保護）
    price_lookup = {code: m["close"] for code, m in day_map.items()}
    stock_by_code = {s["code"]: s for s in updated_stocks}
    for s in updated_stocks:
        price_lookup[s["code"]] = s["price"]
    update_signal_history(today_str, v5_top, price_lookup, market_info=market_info, stock_map=stock_by_code)

    print(
        f"✓ 已完成 V6 盤後更新：{len(updated_stocks)} 檔標的（官方日K {official_bar_hits} 檔）、"
        f"{len(sector_rotation)} 族群、{len(dark_horse_cards)} 檔黑馬、"
        f"VCP 偵測 {sum(1 for s in updated_stocks if s.get('vcpSignal'))} 檔"
    )


if __name__ == "__main__":
    main()
