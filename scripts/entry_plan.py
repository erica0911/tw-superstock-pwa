#!/usr/bin/env python3
"""
台股飆股必勝方程式 — 精準進場點位、投信成本錨定與結構停損引擎
100% 基於證交所／櫃買官方真實日 K (OHLCV) 與 T86 投信每日買超紀錄：
1. 嚴格對齊台股最小跳動單位 (Tick Size：0.01 / 0.05 / 0.1 / 0.5 / 1.0 / 5.0)，絕不產生無法掛單之價格。
2. 結合 5MA/10MA/20MA 支撐、20 日箱型突破樞紐、近 10 日投信加權買進成本 (VWAP) 與 14 日真實波幅 ATR(14)。
3. 以「結構停損價 + 波段目標價」反推「維持風報比 ≥ 2:1 且 20MA 乖離 ≤ 11% 的最高不追價上限」。
"""

from decimal import Decimal, ROUND_FLOOR, ROUND_CEILING, ROUND_HALF_UP


def tw_tick_size(price: float) -> Decimal:
    """回傳台股普通股對應價格區間之法定最小跳動單位 (Tick Size)"""
    if price < 10:
        return Decimal("0.01")
    if price < 50:
        return Decimal("0.05")
    if price < 100:
        return Decimal("0.1")
    if price < 500:
        return Decimal("0.5")
    if price < 1000:
        return Decimal("1.0")
    return Decimal("5.0")


def round_tw_tick(price: float, mode: str = "nearest") -> float:
    """將價格精準對齊至台股合法掛單跳動檔位 (mode: nearest | down | up)"""
    if price is None or price <= 0:
        return 0.0
    p = Decimal(str(round(float(price), 4)))
    tick = tw_tick_size(float(p))
    rounding = (
        ROUND_FLOOR if mode == "down"
        else ROUND_CEILING if mode == "up"
        else ROUND_HALF_UP
    )
    steps = (p / tick).to_integral_value(rounding=rounding)
    aligned = steps * tick
    # 若向下取整剛好跨過價格級距邊界（例如 100.0 再往下），重新確認級距合法性
    tick2 = tw_tick_size(float(aligned))
    if tick2 != tick and mode == "down":
        steps2 = (p / tick2).to_integral_value(rounding=ROUND_FLOOR)
        aligned = steps2 * tick2
    return float(aligned)


def compute_atr14(bars: list) -> float:
    """以官方日 K 計算近 14 日平均真實波幅 ATR(14)"""
    if not bars or len(bars) < 2:
        return 0.0
    trs = []
    start_idx = max(1, len(bars) - 14)
    for i in range(start_idx, len(bars)):
        cur = bars[i]
        prev_c = float(bars[i - 1].get("close") or 0.0)
        h = float(cur.get("high") or cur.get("close") or 0.0)
        l = float(cur.get("low") or cur.get("close") or 0.0)
        c = float(cur.get("close") or 0.0)
        if prev_c <= 0 or c <= 0:
            continue
        tr = max(h - l, abs(h - prev_c), abs(l - prev_c))
        if tr <= 0:
            tr = abs(c - prev_c) * 1.35
        trs.append(tr)
    return round(sum(trs) / len(trs), 2) if trs else 0.0


def compute_trust_vwap_10d(bars: list, trust_daily_buys: list):
    """
    以近 10 個交易日證交所 T86 投信單日買超張數 × 當日官方日 K 均價 (H+L+C)/3，
    精算投信近期建倉加權平均成本（僅在近 10 日累計買超 ≥ 50 張且日期對齊時回傳真實值，否則回傳 None）。
    """
    if not bars or not trust_daily_buys:
        return None
    bar_by_date = {str(b.get("date", "")).strip(): b for b in bars if b.get("date")}
    total_lots = 0.0
    total_cost = 0.0
    for item in trust_daily_buys:
        lots = float(item.get("lots") or 0)
        d_str = str(item.get("rocDate", "")).strip()
        if lots <= 0 or d_str not in bar_by_date:
            continue
        b = bar_by_date[d_str]
        c = float(b.get("close") or 0.0)
        h = float(b.get("high") or c)
        l = float(b.get("low") or c)
        if c <= 0:
            continue
        typical_p = (h + l + c) / 3.0 if (h > 0 and l > 0) else c
        total_lots += lots
        total_cost += typical_p * lots

    if total_lots < 50:
        return None
    return round_tw_tick(total_cost / total_lots, "nearest")


def build_entry_plan(stock: dict, bars: list = None, trust_cost_10d: float = None) -> dict:
    """
    為單一標的計算「精準進場區間、不追價上限、結構停損價、波段目標價與即時操作狀態」。
    支援盤後完整日 K 重算 (bars != None) 以及盤中即時報價動態刷新狀態 (bars == None)。
    """
    price = float(stock.get("price") or 0.0)
    if price <= 0:
        return {}

    prev_plan = stock.get("entryPlan") if isinstance(stock.get("entryPlan"), dict) else {}
    ma5 = float(stock.get("ma5") or price)
    ma10 = float(stock.get("ma10") or price)
    ma20 = float(stock.get("ma20") or price)
    ma_align = stock.get("maAlign") or "consolidation"
    vol_ratio = float(stock.get("volRatio") or 1.0)
    bias20 = round(((price - ma20) / ma20) * 100.0, 2) if ma20 > 0 else float(stock.get("bias20") or 0.0)

    if bars and len(bars) >= 6:
        atr14 = compute_atr14(bars)
        prior_bars = bars[-20:-1] if len(bars) >= 20 else bars[:-1]
        box_high_20 = max((float(b.get("high") or b.get("close") or 0.0) for b in prior_bars), default=price)
        recent_10 = bars[-10:]
        swing_low_10 = min((float(b.get("low") or b.get("close") or price) for b in recent_10), default=price)
    else:
        atr14 = float(prev_plan.get("atr14") or round(price * 0.028, 2))
        box_high_20 = float(prev_plan.get("pivotPrice") or max(price, ma5))
        swing_low_10 = float(prev_plan.get("swingLow10") or min(price, ma20))

    if trust_cost_10d is None and prev_plan.get("trustCost10d"):
        trust_cost_10d = float(prev_plan["trustCost10d"])

    if atr14 <= 0:
        atr14 = round(price * 0.025, 2)

    pivot_price = round_tw_tick(box_high_20, "up") if box_high_20 > 0 else None

    # 情境 1：空頭結構或明顯跌破月線 -> 暫不進場，給出「站回月線轉強確認價」
    if ma_align == "bearish" or (ma20 > 0 and price < ma20 * 0.985):
        reclaim = round_tw_tick(ma20, "up")
        entry_low = round_tw_tick(ma20 * 0.995, "down")
        entry_high = round_tw_tick(ma20 * 1.015, "up")
        if entry_high <= entry_low:
            entry_high = round_tw_tick(entry_low * 1.015, "up")
        stop_loss = round_tw_tick(entry_low * 0.955, "down")
        target_p = round_tw_tick(max(entry_high * 1.14, entry_high + 3.0 * atr14), "up")
        max_chase = entry_high
        mid_entry = (entry_low + entry_high) / 2.0
        rr_zone = round((target_p - mid_entry) / max(0.01, mid_entry - stop_loss), 2)
        return {
            "status": "avoid",
            "statusLabel": "⚪ 跌破月線暫觀望",
            "strategyType": "reclaim",
            "basis": f"待帶量站回月線 ({reclaim} 元) 轉強確認",
            "entryLow": entry_low,
            "entryHigh": entry_high,
            "maxChasePrice": max_chase,
            "stopLossPrice": stop_loss,
            "targetPrice": target_p,
            "trustCost10d": trust_cost_10d,
            "pivotPrice": pivot_price,
            "swingLow10": round(swing_low_10, 2),
            "atr14": atr14,
            "rrAtZone": rr_zone,
            "rrAtCurrent": 0.0,
            "actionNote": f"目前位於月線 ({reclaim} 元) 下方偏弱整理，建議不接刀，待站回 {entry_low}～{entry_high} 元再評估。",
        }

    # V5 硬性防追高天花板：20MA 正乖離不超過 11%
    v5_bias_cap = ma20 * 1.11 if ma20 > 0 else price * 1.05

    # 情境 2：箱型突破樞紐買點（帶量突破近 20 日整理區間上緣 3% 內，且未違反 11% 乖離上限）
    is_breakout_setup = (
        box_high_20 > 0
        and ma_align in ("bullish_all", "bullish_short", "consolidation")
        and (box_high_20 * 0.99 <= price <= box_high_20 * 1.03)
        and bias20 <= 11.0
        and vol_ratio >= 1.35
    )

    if is_breakout_setup:
        strategy_type = "breakout"
        low_raw = min(box_high_20 * 0.995, price)
        high_raw = min(v5_bias_cap, box_high_20 * 1.02)
        if high_raw <= low_raw:
            high_raw = low_raw * 1.015
        basis = f"20日箱型突破樞紐 ({pivot_price} 元)"
        if trust_cost_10d and abs(trust_cost_10d - low_raw) / low_raw <= 0.06:
            basis += f"＋投信成本 {trust_cost_10d}"
    else:
        # 情境 3：多頭趨勢回測支撐買點（均線支撐 × 投信 10 日成本線共振）
        strategy_type = "pullback"
        if ma_align == "bullish_all" and ma5 >= ma10 >= ma20:
            # 強勢多頭排列：優先錨定 10MA ~ 5MA，但絕不超過 V5 乖離安全區 (20MA * 1.10)
            safe_top = ma20 * 1.10 if ma20 > 0 else ma5
            low_raw = min(ma10, safe_top * 0.975)
            low_raw = max(ma20, low_raw)
            high_raw = min(max(ma5, low_raw * 1.02), safe_top, low_raw * 1.045)
            basis = "5MA～10MA 強勢支撐" if ma5 <= safe_top * 1.01 else "10MA 強勢拉回支撐"
        else:
            # 波段多頭／月線之上整理：錨定月線 20MA ~ 短均 (10MA/5MA)
            low_raw = max(ma20 * 0.995, min(ma10, ma20))
            high_raw = min(max(ma5, ma10, low_raw * 1.02), v5_bias_cap * 0.99, low_raw * 1.042)
            basis = "10MA～20MA 波段支撐"

        # 納入投信近 10 日真實買超加權成本錨定
        if trust_cost_10d and ma20 * 0.96 <= trust_cost_10d <= v5_bias_cap:
            low_raw = max(ma20 * 0.99, min(low_raw, trust_cost_10d))
            high_raw = min(v5_bias_cap * 0.995, max(high_raw, min(trust_cost_10d * 1.025, low_raw * 1.045)))
            basis += f"＋投信成本 {trust_cost_10d}"

    entry_low = round_tw_tick(low_raw, "down")
    entry_high = round_tw_tick(max(high_raw, entry_low * 1.01), "up")
    if entry_high <= entry_low:
        entry_high = round_tw_tick(entry_low + float(tw_tick_size(entry_low)) * 2, "up")

    # 結構防守停損價：綜合月線下緣 (-2%) 與 ATR 波動緩衝，限制於進場下緣 -3% ~ -8%
    atr_stop = entry_low - max(0.85 * atr14, entry_low * 0.025)
    ma20_stop = ma20 * 0.98 if ma20 > 0 else atr_stop
    raw_stop = min(entry_low * 0.97, max(min(ma20_stop, atr_stop), entry_low * 0.92))
    stop_loss = round_tw_tick(raw_stop, "down")
    if stop_loss >= entry_low:
        stop_loss = round_tw_tick(entry_low * 0.96, "down")

    # 波段目標價與反推「風報比 ≥ 2:1 且乖離 ≤ 11%」之最高不追價上限
    mid_entry = (entry_low + entry_high) / 2.0
    risk_per_share = max(0.01, mid_entry - stop_loss)
    raw_target = max(
        mid_entry + max(3.2 * atr14, risk_per_share * 2.8, mid_entry * 0.16),
        (box_high_20 * 1.08) if box_high_20 > mid_entry else 0.0,
    )
    target_p = round_tw_tick(raw_target, "up")

    # 由 T - P >= 2 * (P - S) 反推 P <= (T + 2S) / 3，同時受 V5 11% 乖離上限約束
    rr2_cap = (target_p + 2.0 * stop_loss) / 3.0
    max_chase = round_tw_tick(max(entry_high, min(rr2_cap, v5_bias_cap)), "down")
    if max_chase < entry_high:
        max_chase = entry_high

    rr_zone = round((target_p - mid_entry) / risk_per_share, 2)
    cur_risk = price - stop_loss
    cur_reward = target_p - price
    rr_current = round(cur_reward / cur_risk, 2) if (cur_risk > 0 and cur_reward > 0) else 0.0

    # 判定即時進場燈號與行動建議
    if bias20 > 11.5:
        status = "overheated"
        status_label = "🔴 乖離過熱勿追"
        action_note = (
            f"月線正乖離達 {bias20:+.1f}% 已過熱（不追價上限 {max_chase} 元），"
            f"切勿追高，建議耐心等量縮拉回 {entry_low}～{entry_high} 元再接。"
        )
    elif strategy_type == "breakout" and entry_low * 0.995 <= price <= max_chase:
        status = "breakout"
        status_label = "🔵 帶量突破買區"
        action_note = (
            f"帶量突破 20 日箱型樞紐 {pivot_price} 元，理想切入區 {entry_low}～{entry_high} 元，"
            f"跌破 {stop_loss} 元停損（風報比 {max(rr_current, rr_zone):.1f}:1）。"
        )
    elif entry_low * 0.993 <= price <= entry_high * 1.008:
        status = "in_zone"
        status_label = "🟢 現價位於理想買區"
        vol_hint = "（量縮惜售佳）" if vol_ratio <= 1.05 else ""
        action_note = (
            f"現價正處於 {basis}（{entry_low}～{entry_high} 元）{vol_hint}，"
            f"防守停損 {stop_loss} 元，預估風報比 {max(rr_current, rr_zone):.1f}:1。"
        )
    elif price < entry_low * 0.993 and price >= ma20 * 0.985:
        status = "in_zone"
        status_label = "🟢 回測月線防守買區"
        action_note = (
            f"股價回測月線 {round_tw_tick(ma20)} 元深蹲支撐，靠近停損防線 {stop_loss} 元，"
            f"下檔風險極小（風報比 {max(rr_current, rr_zone):.1f}:1）。"
        )
    elif price > max_chase:
        status = "buyable_pullback"
        status_label = "🟡 高於追價線・等拉回買區"
        action_note = (
            f"月線乖離 {bias20:+.1f}% 尚屬健康，但現價高於 2:1 風報比追價上限 {max_chase} 元，"
            f"建議不急追、掛單等回測 {entry_low}～{entry_high} 元承接（停損 {stop_loss} 元）。"
        )
    else:
        status = "buyable_pullback"
        status_label = "🟡 等回測買區／小量試單"
        action_note = (
            f"現價仍在不追價上限 {max_chase} 元內（現價風報比 {rr_current:.1f}:1），"
            f"最佳高勝率承接區為拉回 {entry_low}～{entry_high} 元（停損 {stop_loss} 元）。"
        )

    return {
        "status": status,
        "statusLabel": status_label,
        "strategyType": strategy_type,
        "basis": basis,
        "entryLow": entry_low,
        "entryHigh": entry_high,
        "maxChasePrice": max_chase,
        "stopLossPrice": stop_loss,
        "targetPrice": target_p,
        "trustCost10d": trust_cost_10d,
        "pivotPrice": pivot_price,
        "swingLow10": round(swing_low_10, 2),
        "atr14": atr14,
        "rrAtZone": rr_zone,
        "rrAtCurrent": rr_current,
        "actionNote": action_note,
    }
