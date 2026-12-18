#!/usr/bin/env python3
"""
台股飆股必勝方程式 — 真實歷史台股回測腳本 (Yahoo Finance 真實日 K)
在本機電腦有網路環境下執行：
    python3 backtest/fetch_real_twse_backtest.py

功能：
1. 自動抓取近 3 年加權指數 (^TWII) 與 18 檔台股代表標的真實日 K (OHLCV)。
2. 嚴格無未來函數（第 t 日收盤出訊號 -> 第 t+1 日開盤進場），納入台股手續費 (0.1425% × 2.8折) + 證交稅 (0.3%) + 滑價。
3. 比較 V1 基準版 vs V2 大盤多頭濾網 vs V3 防追高濾網 vs V4 分批鎖利月線續抱 vs V5 終極狙擊版之真實勝率、獲利因子與最大回撤。
"""

import json
import urllib.request
from datetime import datetime

TICKERS = [
    ("3017.TW", "奇鋐"), ("2059.TW", "川湖"), ("2330.TW", "台積電"),
    ("3131.TWO", "弘塑"), ("2345.TW", "智邦"), ("3653.TW", "健策"),
    ("2382.TW", "廣達"), ("3665.TW", "貿聯-KY"), ("1519.TW", "華城"),
    ("2454.TW", "聯發科"), ("3324.TWO", "雙鴻"), ("2317.TW", "鴻海"),
    ("3661.TW", "世芯-KY"), ("2308.TW", "台達電"), ("3363.TWO", "上詮"),
    ("3231.TW", "緯創"), ("2603.TW", "長榮"), ("2002.TW", "中鋼"),
]

ROUND_TRIP_COST = 0.0062  # 手續費(2.8折) + 0.3% 證交稅 + 雙邊滑價


def fetch_yahoo(symbol: str, range_str: str = "3y"):
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range={range_str}&interval=1d"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=12) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    res = data["chart"]["result"][0]
    ts = res["timestamp"]
    q = res["indicators"]["quote"][0]
    bars = []
    for i, t in enumerate(ts):
        o, h, l, c, v = q["open"][i], q["high"][i], q["low"][i], q["close"][i], q["volume"][i]
        if None in (o, h, l, c) or c <= 0:
            continue
        bars.append({
            "date": datetime.utcfromtimestamp(t).strftime("%Y-%m-%d"),
            "open": float(o),
            "high": float(h),
            "low": float(l),
            "close": float(c),
            "volume": float(v or 0),
        })
    return bars


def enrich(bars):
    for i, b in enumerate(bars):
        def ma(n, key="close"):
            s = bars[max(0, i - n + 1): i + 1]
            return sum(x[key] for x in s) / len(s)

        b["ma5"] = ma(5)
        b["ma10"] = ma(10)
        b["ma20"] = ma(20)
        b["ma60"] = ma(60)
        prev_vol = sum(x["volume"] for x in bars[max(0, i - 5): i]) / max(1, min(5, i)) if i > 0 else b["volume"]
        b["vol_ratio"] = b["volume"] / max(1.0, prev_vol)
        b["bias20"] = ((b["close"] - b["ma20"]) / b["ma20"]) * 100
        rng = max(0.01, b["high"] - b["low"])
        b["upper_wick"] = (b["high"] - max(b["open"], b["close"])) / rng
        b["ret20"] = (b["close"] - bars[i - 20]["close"]) / bars[i - 20]["close"] if i >= 20 else 0.0
    return bars


def run_backtest(market_map, stock_data, cfg):
    all_dates = sorted(market_map.keys())
    trades = []
    equity = 100.0
    peak = 100.0
    max_dd = 0.0
    active = {}

    for idx in range(60, len(all_dates) - 1):
        d = all_dates[idx]
        next_d = all_dates[idx + 1]
        mkt = market_map[d]

        # 1. 出場檢查
        for sym in list(active.keys()):
            pos = active[sym]
            b = stock_data[sym].get(d)
            if not b:
                continue
            pos["hold"] += 1
            pos["peak"] = max(pos["peak"], b["high"])

            if cfg["partial"] > 0 and not pos["partial_taken"]:
                tp = pos["entry"] * (1 + cfg["partial"] / 100)
                if b["high"] >= tp:
                    pos["partial_taken"] = True
                    pos["partial_ret"] = (tp - pos["entry"]) / pos["entry"] - ROUND_TRIP_COST
                    pos["stop"] = max(pos["stop"], pos["entry"] * 1.01)

            if pos["partial_taken"] and cfg["trail"] > 0:
                pos["stop"] = max(pos["stop"], pos["peak"] * (1 - cfg["trail"] / 100))

            exit_p = None
            if b["low"] <= pos["stop"]:
                exit_p = min(b["open"], pos["stop"])
            elif cfg["ma20_exit"] and pos["partial_taken"] and b["close"] < b["ma20"]:
                exit_p = b["close"]
            elif pos["hold"] >= cfg["max_hold"]:
                exit_p = b["close"]

            if exit_p is not None:
                rem_ret = (exit_p - pos["entry"]) / pos["entry"] - ROUND_TRIP_COST
                net_ret = 0.5 * pos["partial_ret"] + 0.5 * rem_ret if pos["partial_taken"] else rem_ret
                equity *= (1 + net_ret * 0.2)
                peak = max(peak, equity)
                max_dd = max(max_dd, (peak - equity) / peak * 100)
                trades.append(net_ret * 100)
                del active[sym]

        # 2. 進場掃描
        if len(active) < 5:
            mkt_ok = mkt["close"] > mkt["ma20"]
            if not cfg["mkt_filter"] or mkt_ok:
                cands = []
                for sym, by_date in stock_data.items():
                    if sym in active or d not in by_date or next_d not in by_date:
                        continue
                    b = by_date[d]
                    bull = b["close"] > b["ma5"] > b["ma10"] > b["ma20"] > b["ma60"]
                    if not bull or b["vol_ratio"] < cfg["min_vol"]:
                        continue
                    if cfg["anti_chase"] and (b["bias20"] > cfg["max_bias"] or (b["upper_wick"] > 0.5 and b["vol_ratio"] > 2.0)):
                        continue
                    if cfg["use_rs"] and b["ret20"] <= mkt["ret20"]:
                        continue
                    cands.append((b["ret20"] - mkt["ret20"], sym, by_date[next_d]["open"]))

                cands.sort(reverse=True)
                for _, sym, next_open in cands:
                    if len(active) >= 5:
                        break
                    active[sym] = {
                        "entry": next_open,
                        "peak": next_open,
                        "stop": next_open * (1 - cfg["stop"] / 100),
                        "partial_taken": False,
                        "partial_ret": 0.0,
                        "hold": 0,
                    }

    wins = [x for x in trades if x > 0]
    losses = [x for x in trades if x <= 0]
    wr = len(wins) / len(trades) * 100 if trades else 0.0
    gp = sum(wins)
    gl = abs(sum(losses))
    pf = gp / gl if gl > 0 else (9.99 if gp > 0 else 0.0)
    return len(trades), wr, pf, equity - 100.0, max_dd


def main():
    import argparse
    parser = argparse.ArgumentParser(description="台股飆股必勝方程式 — 真實歷史台股回測")
    parser.add_argument("--range", default="10y", choices=["3y", "5y", "10y", "max"], help="歷史回測區間 (預設 10y)")
    args = parser.parse_args()

    print(f"正在從 Yahoo Finance 抓取 {args.range} 台股真實歷史日 K...")
    mkt_bars = enrich(fetch_yahoo("^TWII", args.range))
    market_map = {b["date"]: b for b in mkt_bars}
    stock_data = {}
    for sym, name in TICKERS:
        try:
            bars = enrich(fetch_yahoo(sym, args.range))
            stock_data[sym] = {b["date"]: b for b in bars}
            print(f"  ✓ {sym} {name}: {len(bars)} 交易日")
        except Exception as exc:
            print(f"  ✗ {sym} {name}: 略過 ({exc})")

    versions = [
        {"name": "V1 基準版（原版多頭帶量）", "mkt_filter": False, "anti_chase": False, "use_rs": False, "min_vol": 1.3, "max_bias": 99, "stop": 8, "partial": 0, "trail": 0, "ma20_exit": False, "max_hold": 20},
        {"name": "V2 加入大盤多頭濾網", "mkt_filter": True, "anti_chase": False, "use_rs": False, "min_vol": 1.3, "max_bias": 99, "stop": 8, "partial": 0, "trail": 0, "ma20_exit": False, "max_hold": 20},
        {"name": "V3 加入防追高+避雷針濾網", "mkt_filter": True, "anti_chase": True, "use_rs": False, "min_vol": 1.3, "max_bias": 11, "stop": 8, "partial": 0, "trail": 0, "ma20_exit": False, "max_hold": 20},
        {"name": "V4 分批鎖利(+10%出半)+月線續抱", "mkt_filter": True, "anti_chase": True, "use_rs": False, "min_vol": 1.3, "max_bias": 11, "stop": 8, "partial": 10, "trail": 10, "ma20_exit": True, "max_hold": 30},
        {"name": "V5 終極狙擊版(RS領漲+分批鎖利)", "mkt_filter": True, "anti_chase": True, "use_rs": True, "min_vol": 1.4, "max_bias": 11, "stop": 8, "partial": 9, "trail": 10, "ma20_exit": True, "max_hold": 30},
    ]

    print(f"\n=== 台股真實歷史日 K ({args.range}) 回測結果 ===")
    for v in versions:
        n, wr, pf, ret, mdd = run_backtest(market_map, stock_data, v)
        print(f"{v['name']:<28} | 交易 {n:4d} 筆 | 勝率 {wr:5.1f}% | PF {pf:4.2f} | 累計報酬 {ret:+7.1f}% | MDD {mdd:5.1f}%")


if __name__ == "__main__":
    main()
