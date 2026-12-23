#!/usr/bin/env python3
"""
台股飆股必勝方程式 — Podcast AI 音檔內化與趨勢選股引擎
- 零外部套件依賴（純 Python 標準函式庫），適合 GitHub Actions 免費排程
- 當設定 GEMINI_API_KEY 時：自動下載未分析過的新集數 MP3，透過 Gemini Files API + generateContent
  跳過業配與閒聊，直接內化出「核心觀點、看多／警戒趨勢、點名公司與對應台股板塊」，
  並快取至 data/podcast_cache.json（每集僅分析一次）。
- 未設定 GEMINI_API_KEY 時：自動退回「除業配＋精準單字邊界關鍵字＋多空語氣」解析模式。
- 最後將內化趨勢與全市場上市櫃籌碼／V5 評分交叉驗證，產出具體台股「趨勢共鳴標的」。
"""

import hashlib
import json
import os
import re
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

TZ_TW = timezone(timedelta(hours=8))
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE_PATH = os.path.join(ROOT_DIR, "data", "podcast_cache.json")

GEMINI_API_BASE = "https://generativelanguage.googleapis.com"
DEFAULT_GEMINI_MODELS = ("gemini-flash-latest", "gemini-2.5-flash", "gemini-pro-latest")
MAX_AUDIO_BYTES = 95 * 1024 * 1024  # 95 MB safety cap
_DISCOVERED_MODELS_CACHE = None


def _discover_gemini_models(api_key: str) -> list:
    """動態向 Gemini API 查詢目前帳號可用的最新 Flash / Pro 模型，避免版本更迭造成 404"""
    global _DISCOVERED_MODELS_CACHE
    if _DISCOVERED_MODELS_CACHE is not None:
        return list(_DISCOVERED_MODELS_CACHE)

    preferred = os.environ.get("GEMINI_MODEL", "").strip()
    candidates = []
    if preferred:
        candidates.append(preferred)

    try:
        url = f"{GEMINI_API_BASE}/v1beta/models?key={urllib.parse.quote(api_key)}"
        with urllib.request.urlopen(url, timeout=15) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        flash_models = []
        pro_models = []
        skip_tokens = ("embedding", "imagen", "veo", "tts", "aqa", "robotics", "computer-use", "image", "audio-dialog", "live", "2.0", "1.5", "1.0")
        for m in payload.get("models", []):
            name = (m.get("name") or "").replace("models/", "").strip()
            methods = m.get("supportedGenerationMethods") or []
            if not name.startswith("gemini-") or "generateContent" not in methods:
                continue
            low = name.lower()
            if any(tok in low for tok in skip_tokens):
                continue
            if "flash" in low:
                flash_models.append(name)
            elif "pro" in low:
                pro_models.append(name)

        # 優先選最新主版本且非 lite 的 flash（例如 gemini-flash-latest, gemini-3-flash, gemini-3.0-flash）
        flash_models.sort(key=lambda n: ("latest" in n, "lite" not in n, "preview" not in n, n), reverse=True)
        pro_models.sort(key=lambda n: ("latest" in n, "preview" not in n, n), reverse=True)
        for m in flash_models[:4] + pro_models[:2]:
            if m not in candidates:
                candidates.append(m)
    except Exception:
        pass

    for fallback in DEFAULT_GEMINI_MODELS:
        if fallback not in candidates:
            candidates.append(fallback)

    _DISCOVERED_MODELS_CACHE = candidates[:6]
    print(f"  ✓ 偵測可用 Gemini 模型優先序：{', '.join(_DISCOVERED_MODELS_CACHE)}")
    return list(_DISCOVERED_MODELS_CACHE)

# 業配與節目固定制式文案過濾規則
AD_PATTERNS = [
    re.compile(r"本集節目由.{0,40}贊助", re.I),
    re.compile(r"(折扣碼|優惠碼|優惠代碼|專屬優惠|專屬連結|結帳輸入|限時優惠|退款保證)", re.I),
    re.compile(r"(眠豆腐|芝麻豆腐|眠豆沙|瘦豆沙|NordVPN|Saily|Surfshark|Travel Blue|傳送門)", re.I),
    re.compile(r"Hosting provided by SoundOn", re.I),
    re.compile(r"節目內容純屬主持人與來賓個人經驗分享.{0,80}", re.I),
    re.compile(r"https?://\S+", re.I),
    re.compile(r"#[A-Za-z0-9_\u4e00-\u9fff]+"),
]

# RSS 文字多空語氣輔助詞
BULLISH_CUES = ("續買", "加碼", "反彈", "創高", "受惠", "漲價", "缺貨", "大買", "爆發", "看好", "主力", "強勢", "善意")
CAUTION_CUES = ("大跌", "停損", "利空", "泡沫", "過熱", "警戒", "沒收", "重挫", "下修", "衰退", "風險", "小心")

SECTOR_GUIDE_TEXT = """
可用的 sectorId（請盡量對應至最貼近的一個，若屬於總經／聯準會／大盤則填 macro）：
- satellite: 低軌衛星 / 太空通訊（昇達科、華通、啟碁、SpaceX）
- cyber: 資安軟體 / 數位憑證（安碁資訊、資通、零壹）
- semi: 晶圓代工 / 半導體設備（台積電、日月光、弘塑、CoWoS、先進封裝）
- aiserver: AI 伺服器與電源（鴻海、廣達、緯創、川湖、台達電、NVIDIA、CSP）
- thermal: AI 散熱與高速傳輸（奇鋐、健策、雙鴻、貿聯-KY、液冷）
- pcb: CCL / PCB 與載板（台光電、聯茂、欣興、台燿、南電）
- icdesign: IC 設計 / ASIC（聯發科、世芯-KY、創意、信驊）
- optics: 網通 / 光通訊 CPO（智邦、上詮、矽光子、800G、1.6T）
- memory: 記憶體與被動元件（南亞科、華邦電、美光、HBM、DRAM、NAND、MLCC）
- power: 重電綠能與電機（華城、中興電、士電、核電、電網、電力）
- biotech: 生技醫療與隱眼（視陽、藥華藥、保瑞）
- shipping: 航運與航空（長榮、陽明、長榮航）
- finance: 權值金融與壽險（富邦金、國泰金、中信金）
- trad: 傳產塑化與鋼鐵（台塑、中鋼）
- macro: 總經 / 聯準會 / 關稅 / 國安基金與大盤資金
""".strip()


def match_keyword(keyword: str, text: str) -> bool:
    """中文字串採子字串比對；純英文/數字關鍵字採單字邊界比對（避免 Saily 誤判為 AI）"""
    if not keyword or not text:
        return False
    if re.fullmatch(r"[A-Za-z0-9._\-\s]+", keyword):
        pattern = r"(?<![A-Za-z0-9])" + re.escape(keyword) + r"(?![A-Za-z0-9])"
        return re.search(pattern, text, re.I) is not None
    return keyword.lower() in text.lower()


def clean_rss_description(raw_html: str) -> str:
    """清除 HTML 標籤與常見業配／制式免責文案，保留實質節目內容"""
    text = re.sub(r"<br\s*/?>", "\n", raw_html or "", flags=re.I)
    text = re.sub(r"</p>|</div>|</li>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in text.splitlines()]
    kept = []
    for ln in lines:
        if not ln or len(ln) < 3:
            continue
        if any(pat.search(ln) for pat in AD_PATTERNS):
            continue
        kept.append(ln)
    cleaned = " ".join(kept)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def load_podcast_cache() -> dict:
    if not os.path.exists(CACHE_PATH):
        return {"updatedAt": "", "episodes": {}}
    try:
        with open(CACHE_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and isinstance(data.get("episodes"), dict):
            return data
    except Exception:
        pass
    return {"updatedAt": "", "episodes": {}}


def save_podcast_cache(cache: dict):
    eps = cache.get("episodes", {})
    # 保留最近 40 集，避免檔案無限膨脹
    if len(eps) > 40:
        sorted_keys = sorted(
            eps.keys(),
            key=lambda k: eps[k].get("analyzedAt", ""),
            reverse=True,
        )
        cache["episodes"] = {k: eps[k] for k in sorted_keys[:40]}
    cache["updatedAt"] = datetime.now(TZ_TW).strftime("%Y-%m-%d %H:%M TST")
    os.makedirs(os.path.dirname(CACHE_PATH), exist_ok=True)
    with open(CACHE_PATH, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False, indent=2)


def _episode_cache_key(ep: dict) -> str:
    raw = ep.get("guid") or ep.get("link") or f"{ep.get('podcast', '')}:{ep.get('title', '')}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def _download_audio_temp(audio_url: str, timeout: int = 45):
    req = urllib.request.Request(
        audio_url,
        headers={
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36",
            "Accept": "audio/*,*/*",
        },
    )
    fd, tmp_path = tempfile.mkstemp(prefix="pod_", suffix=".mp3")
    total = 0
    mime_type = "audio/mpeg"
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp, os.fdopen(fd, "wb") as out:
            ct = (resp.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if ct in ("audio/mpeg", "audio/mp4", "audio/aac", "audio/ogg", "audio/wav", "audio/flac", "audio/webm"):
                mime_type = ct
            elif ct in ("audio/mp3", "audio/x-mpeg", "audio/mpeg3"):
                mime_type = "audio/mpeg"
            elif ".m4a" in audio_url.lower():
                mime_type = "audio/mp4"
            else:
                mime_type = "audio/mpeg"
            while True:
                chunk = resp.read(262144)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_AUDIO_BYTES:
                    raise ValueError(f"音檔超過上限 ({MAX_AUDIO_BYTES // (1024 * 1024)}MB)")
                out.write(chunk)
        return tmp_path, total, mime_type
    except Exception:
        try:
            os.remove(tmp_path)
        except OSError:
            pass
        raise


def _gemini_upload_file(file_path: str, file_size: int, mime_type: str, display_name: str, api_key: str) -> dict:
    # 1. Start resumable upload
    start_url = f"{GEMINI_API_BASE}/upload/v1beta/files?key={urllib.parse.quote(api_key)}"
    meta_bytes = json.dumps({"file": {"display_name": display_name[:80]}}).encode("utf-8")
    start_req = urllib.request.Request(
        start_url,
        data=meta_bytes,
        headers={
            "X-Goog-Upload-Protocol": "resumable",
            "X-Goog-Upload-Command": "start",
            "X-Goog-Upload-Header-Content-Length": str(file_size),
            "X-Goog-Upload-Header-Content-Type": mime_type,
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(start_req, timeout=30) as resp:
        upload_url = resp.headers.get("X-Goog-Upload-URL") or resp.headers.get("x-goog-upload-url")
    if not upload_url:
        raise RuntimeError("Gemini Files API 未回傳上傳網址")

    # 2. Upload bytes
    with open(file_path, "rb") as f:
        audio_bytes = f.read()

    up_req = urllib.request.Request(
        upload_url,
        data=audio_bytes,
        headers={
            "Content-Length": str(file_size),
            "X-Goog-Upload-Offset": "0",
            "X-Goog-Upload-Command": "upload, finalize",
        },
        method="POST",
    )
    with urllib.request.urlopen(up_req, timeout=120) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    file_info = payload.get("file", payload)
    file_name = file_info.get("name")
    file_uri = file_info.get("uri")
    if not file_name or not file_uri:
        raise RuntimeError("Gemini Files API 上傳回應缺少 uri/name")

    # 3. Wait until ACTIVE
    for _ in range(15):
        state = file_info.get("state", "ACTIVE")
        if state == "ACTIVE":
            return file_info
        if state == "FAILED":
            raise RuntimeError("Gemini 處理音檔失敗")
        time.sleep(2)
        poll_url = f"{GEMINI_API_BASE}/v1beta/{file_name}?key={urllib.parse.quote(api_key)}"
        with urllib.request.urlopen(poll_url, timeout=20) as resp:
            file_info = json.loads(resp.read().decode("utf-8"))
    return file_info


def _gemini_delete_file(file_name: str, api_key: str):
    if not file_name:
        return
    try:
        del_url = f"{GEMINI_API_BASE}/v1beta/{file_name}?key={urllib.parse.quote(api_key)}"
        req = urllib.request.Request(del_url, method="DELETE")
        with urllib.request.urlopen(req, timeout=15):
            pass
    except Exception:
        pass


def _extract_json_block(text: str) -> dict:
    raw = (text or "").strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", raw, re.S)
        if m:
            return json.loads(m.group(0))
        raise


def analyze_episode_with_gemini(ep: dict, api_key: str) -> dict:
    """下載 Podcast 音檔並交由 Gemini 內化產出結構化趨勢與點名標的"""
    audio_url = ep.get("audioUrl", "")
    if not audio_url or not audio_url.startswith(("https://", "http://")):
        raise ValueError("缺少有效音檔網址")

    tmp_path, size_bytes, mime_type = _download_audio_temp(audio_url)
    remote_name = ""
    try:
        file_info = _gemini_upload_file(tmp_path, size_bytes, mime_type, ep.get("title", "podcast"), api_key)
        remote_name = file_info.get("name", "")
        file_uri = file_info["uri"]

        prompt = (
            f"你是專業的台灣股市研究員。請仔細聆聽這集財經 Podcast《{ep.get('podcast', '')} - {ep.get('title', '')}》，"
            "【完全忽略所有業配廣告、折扣碼、閒聊與生活雜談】，只內化與台股／美股／產業供應鏈／總經有關的實質投資重點。\n\n"
            f"{SECTOR_GUIDE_TEXT}\n\n"
            "請嚴格以純 JSON 格式回覆（不要加多餘說明文字），Schema 如下：\n"
            "{\n"
            '  "keyPoints": ["3到4條精煉重點，每條25~55字，直講核心產業與投資邏輯"],\n'
            '  "trends": [\n'
            "    {\n"
            '      "theme": "趨勢主題名稱（如：低軌衛星與太空資料中心、AI散熱液冷、記憶體報價反轉）",\n'
            '      "sectorId": "從上方列表選一個最貼近的 sectorId",\n'
            '      "stance": "bullish 或 neutral 或 caution",\n'
            '      "rationale": "一句話說明節目中的核心看多或看空邏輯（20~45字）",\n'
            '      "mentionedCompanies": ["節目中實際點名或強烈關聯的公司名稱或台股4碼代號，最多5個"]\n'
            "    }\n"
            "  ],\n"
            '  "riskWarnings": ["若節目有提醒過熱、追高、估值或總經風險，列1~2條；沒有則空陣列"]\n'
            "}"
        )

        models = _discover_gemini_models(api_key)

        errs = []
        for model in models:
            gen_url = f"{GEMINI_API_BASE}/v1beta/models/{model}:generateContent?key={urllib.parse.quote(api_key)}"
            body = {
                "contents": [
                    {
                        "parts": [
                            {"file_data": {"mime_type": mime_type, "file_uri": file_uri}},
                            {"text": prompt},
                        ]
                    }
                ],
                "generationConfig": {
                    "temperature": 0.2,
                    "responseMimeType": "application/json",
                },
            }
            req = urllib.request.Request(
                gen_url,
                data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=180) as resp:
                    res = json.loads(resp.read().decode("utf-8"))
                parts = res.get("candidates", [{}])[0].get("content", {}).get("parts", [])
                text = "".join(p.get("text", "") for p in parts if isinstance(p, dict))
                parsed = _extract_json_block(text)
                return {
                    "aiAnalyzed": True,
                    "model": model,
                    "analyzedAt": datetime.now(TZ_TW).strftime("%Y-%m-%d %H:%M TST"),
                    "keyPoints": [str(x).strip() for x in (parsed.get("keyPoints") or [])[:4] if str(x).strip()],
                    "trends": [
                        {
                            "theme": str(t.get("theme", "")).strip(),
                            "sectorId": str(t.get("sectorId", "macro")).strip().lower(),
                            "stance": t.get("stance") if t.get("stance") in ("bullish", "neutral", "caution") else "neutral",
                            "rationale": str(t.get("rationale", "")).strip(),
                            "mentionedCompanies": [str(c).strip() for c in (t.get("mentionedCompanies") or [])[:5] if str(c).strip()],
                        }
                        for t in (parsed.get("trends") or [])[:4]
                        if str(t.get("theme", "")).strip()
                    ],
                    "riskWarnings": [str(x).strip() for x in (parsed.get("riskWarnings") or [])[:2] if str(x).strip()],
                }
            except urllib.error.HTTPError as e:
                err_txt = re.sub(r"\s+", " ", e.read().decode("utf-8", errors="replace"))[:120]
                errs.append(f"{model}({e.code}): {err_txt}")
                if e.code in (400, 404, 429, 503):
                    continue
                raise
            except Exception as e:
                errs.append(f"{model}: {e}")
                continue
        raise RuntimeError(" | ".join(errs))
    finally:
        _gemini_delete_file(remote_name, api_key)
        try:
            os.remove(tmp_path)
        except OSError:
            pass


def _fallback_text_analysis(ep: dict, trend_keywords: dict, topic_to_sector: dict) -> dict:
    """無 GEMINI_API_KEY 或非新集數時的除業配＋精準邊界關鍵字分析"""
    title = ep.get("title", "")
    clean_desc = ep.get("cleanDesc", "")
    combined = f"{title} {clean_desc}"

    bull_hits = sum(1 for c in BULLISH_CUES if c in combined)
    caut_hits = sum(1 for c in CAUTION_CUES if c in combined)
    default_stance = "caution" if caut_hits > bull_hits else ("bullish" if bull_hits > 0 else "neutral")

    trends = []
    for topic, kws in trend_keywords.items():
        matched_kws = [kw for kw in kws if match_keyword(kw, combined)]
        if matched_kws:
            trends.append({
                "theme": topic,
                "sectorId": topic_to_sector.get(topic, "macro"),
                "stance": default_stance,
                "rationale": f"節目標題／大綱提及 {', '.join(matched_kws[:3])}",
                "mentionedCompanies": matched_kws[:3],
            })

    key_points = []
    if clean_desc and clean_desc != title:
        key_points.append(clean_desc[:120] + ("..." if len(clean_desc) > 120 else ""))
    elif title and not re.fullmatch(r"EP\d+\s*\|\s*\W+", title):
        key_points.append(title)

    return {
        "aiAnalyzed": False,
        "keyPoints": key_points,
        "trends": trends[:3],
        "riskWarnings": ["節目提及市場修正或停損風險，操作請嚴守乖離與停損紀律"] if default_stance == "caution" else [],
    }


def enrich_podcast_episodes(episodes: list, trend_keywords: dict, topic_to_sector: dict) -> tuple:
    """結合快取與 Gemini 音檔內化，回傳 (enriched_episodes, ai_enabled_bool)"""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    max_new_ai = int(os.environ.get("PODCAST_AI_MAX_NEW", "2") or "2")
    cache = load_podcast_cache()
    cached_eps = cache.setdefault("episodes", {})
    cache_dirty = False
    ai_used_count = 0
    new_ai_calls = 0
    ai_notes = []

    # 依權重高優先（股癌 3x → 兆華 2x → 其他）
    for ep in episodes:
        key = _episode_cache_key(ep)
        hit = cached_eps.get(key)
        analysis = None

        if hit and hit.get("aiAnalyzed"):
            analysis = hit
            ai_used_count += 1
        elif api_key and ep.get("audioUrl") and new_ai_calls < max_new_ai:
            new_ai_calls += 1
            try:
                print(f"  🎙️ Gemini 正在聆聽內化：{ep['podcast']} - {ep['title']} ...")
                analysis = analyze_episode_with_gemini(ep, api_key)
                cached_eps[key] = analysis
                cache_dirty = True
                ai_used_count += 1
                print(f"    ✓ 完成內化：{len(analysis['keyPoints'])} 條重點、{len(analysis['trends'])} 項趨勢")
            except Exception as e:
                safe_err = str(e).replace(api_key, "***")[:220]
                ai_notes.append(f"{ep['title']}: {safe_err}")
                print(f"  [WARN] Gemini 音檔內化失敗 ({ep['title']}): {safe_err}")

        if not analysis:
            analysis = _fallback_text_analysis(ep, trend_keywords, topic_to_sector)

        ep["aiAnalyzed"] = bool(analysis.get("aiAnalyzed", False))
        ep["keyPoints"] = analysis.get("keyPoints", [])
        ep["trends"] = analysis.get("trends", [])
        ep["riskWarnings"] = analysis.get("riskWarnings", [])
        ep["topics"] = [t["theme"] for t in ep["trends"][:3]]

        if ep["keyPoints"]:
            ep["summary"] = " ｜ ".join(ep["keyPoints"][:2])
        elif ep.get("cleanDesc"):
            ep["summary"] = ep["cleanDesc"][:130] + ("..." if len(ep["cleanDesc"]) > 130 else "")
        else:
            ep["summary"] = "本集 RSS 簡介僅含業配文案（設定 GEMINI_API_KEY 後將自動聽音檔內化重點）"

    if cache_dirty:
        save_podcast_cache(cache)

    return episodes, ai_used_count > 0, ai_notes


def _parse_pub_date(pub_str: str):
    """解析 RSS pubDate (例如 'Wed, 23 Dec 2026') 取得日期，失敗回傳 None"""
    s = (pub_str or "").strip()
    if not s:
        return None
    for fmt in ("%a, %d %b %Y", "%Y-%m-%d", "%d %b %Y"):
        try:
            return datetime.strptime(s[:16].strip(), fmt).replace(tzinfo=TZ_TW)
        except ValueError:
            continue
    return None


def _recency_weight(ep_date, ref_date, rank_in_pod: int) -> float:
    """時間衰減權重：最新集數 (0~2天) 1.0x，越舊權重越低，讓立場緊貼最新觀點"""
    if ep_date and ref_date:
        age_days = max(0, (ref_date.date() - ep_date.date()).days)
        if age_days <= 2:
            return 1.0
        if age_days <= 5:
            return 0.65
        if age_days <= 9:
            return 0.35
        return 0.15
    # 無日期時依同節目新舊順序衰減
    return (1.0, 0.7, 0.4, 0.2)[min(rank_in_pod, 3)]


def synthesize_trends_and_picks(
    episodes: list,
    sector_baskets: list,
    updated_stocks: list,
    day_map: dict,
    inst_map: dict,
    rev_map: dict,
    evaluate_v5_fn,
) -> dict:
    """
    將 Podcast 內化出的趨勢與點名公司，跟台股真實行情、三大法人、投信連買與 V5 評分交叉驗證，
    並對舊集數套用時間衰減權重，確保立場（偏多／中性／警戒）緊貼最新 1～2 集轉向。
    """
    sector_by_id = {b["id"]: b for b in sector_baskets}
    stock_by_code = {s["code"]: s for s in updated_stocks}
    stock_by_name = {s["name"]: s for s in updated_stocks}
    day_by_name = {v["name"]: (code, v) for code, v in day_map.items() if v.get("name")}

    parsed_dates = [_parse_pub_date(ep.get("pubDate", "")) for ep in episodes]
    valid_dates = [d for d in parsed_dates if d is not None]
    ref_date = max(valid_dates) if valid_dates else datetime.now(TZ_TW)
    pod_seen = {}

    # 1. 彙整各趨勢主題熱度與多空立場（含時間衰減權重）
    topic_agg = {}
    for ep, ep_date in zip(episodes, parsed_dates):
        weight = int(ep.get("weight", 1) or 1)
        ai_boost = 2 if ep.get("aiAnalyzed") else 1
        pod_label = ep.get("podcast", "").replace(" ★重點", "")
        rank_in_pod = pod_seen.get(pod_label, 0)
        pod_seen[pod_label] = rank_in_pod + 1
        decay = _recency_weight(ep_date, ref_date, rank_in_pod)
        ep_score = round(weight * ai_boost * decay, 2)
        ep_sort_ts = ep_date.timestamp() if ep_date else 0.0

        for tr in ep.get("trends", []):
            theme = tr.get("theme", "").strip()
            if not theme:
                continue
            sid = tr.get("sectorId", "macro")
            stance = tr.get("stance", "neutral")
            key = sid if sid in sector_by_id else theme

            if key not in topic_agg:
                topic_agg[key] = {
                    "topic": sector_by_id[sid]["name"] if sid in sector_by_id else theme,
                    "rawTheme": theme,
                    "sectorId": sid,
                    "mentions": 0.0,
                    "bullScore": 0.0,
                    "neutScore": 0.0,
                    "cautScore": 0.0,
                    "rationales": [],
                    "sources": [],
                    "mentionedCompanies": [],
                }
            agg = topic_agg[key]
            agg["mentions"] += ep_score
            if stance == "bullish":
                agg["bullScore"] += ep_score
            elif stance == "caution":
                agg["cautScore"] += ep_score
            else:
                agg["neutScore"] += ep_score
            rat = (tr.get("rationale") or "").strip()
            if rat and all(r[2] != rat for r in agg["rationales"]):
                agg["rationales"].append((ep_sort_ts, ep_score, rat))
            if pod_label and pod_label not in agg["sources"]:
                agg["sources"].append(pod_label)
            for comp in tr.get("mentionedCompanies", []):
                if comp and comp not in agg["mentionedCompanies"]:
                    agg["mentionedCompanies"].append(comp)

    hot_topics = []
    for agg in sorted(topic_agg.values(), key=lambda x: x["mentions"], reverse=True)[:6]:
        # 依加權後的偏多 / 中性 / 警戒得分決定立場（最新集數權重最高）
        b_s, n_s, c_s = agg["bullScore"], agg["neutScore"], agg["cautScore"]
        if c_s >= b_s and c_s > 0 and c_s >= n_s * 0.8:
            stance = "caution"
            stance_label = "警戒／防過熱"
        elif b_s > c_s and b_s >= n_s:
            stance = "bullish"
            stance_label = "偏多聚焦"
        else:
            stance = "neutral"
            stance_label = "中性追蹤"

        # 理由優先取最新、權重最高的集數
        agg["rationales"].sort(key=lambda x: (x[0], x[1]), reverse=True)
        top_rationale = agg["rationales"][0][2] if agg["rationales"] else ""

        hot_topics.append({
            "topic": agg["topic"],
            "rawTheme": agg["rawTheme"],
            "sectorId": agg["sectorId"],
            "mentions": round(agg["mentions"], 1),
            "stance": stance,
            "stanceLabel": stance_label,
            "rationale": top_rationale,
            "sources": agg["sources"][:3],
            "mentionedCompanies": agg["mentionedCompanies"][:5],
        })

    # 2. 針對前 4 大趨勢交叉驗證台股標的
    picks_map = {}

    def _register_pick(code: str, topic_item: dict, is_direct_mention: bool):
        if not code or code in picks_map:
            return
        st = stock_by_code.get(code)
        dm = day_map.get(code)
        if not st and not dm:
            return

        if st:
            total_score, _, _, _, sniper_ok = evaluate_v5_fn(st)
            name = st["name"]
            sector = st["sector"]
            price = st["price"]
            change_pct = st["changePct"]
            trust_days = st.get("trustBuyDays", 0)
            inst_net = st.get("instNet5d", 0)
            bias20 = st.get("bias20", 0.0)
            pullback = bool(st.get("pullbackSignal", False))
            new_high = bool(st.get("newHigh60d", False))
            ma_align = st.get("maAlign", "consolidation")
            rev_yoy = st.get("revYoY", 0.0)
            in_radar = True
        else:
            name = dm["name"]
            sector = topic_item["topic"]
            price = dm["close"]
            change_pct = dm["changePct"]
            inst_info = inst_map.get(code, {})
            trust_days = inst_info.get("trustBuyDays", 0)
            inst_net = inst_info.get("instNet5d", 0)
            bias20 = 0.0
            pullback = False
            new_high = False
            ma_align = "bullish_short" if change_pct > 0 else "consolidation"
            rev_yoy = rev_map.get(code, 0.0)
            total_score = 72 if (trust_days >= 2 or inst_net > 500) else 62
            sniper_ok = False
            in_radar = False

        # 籌碼與乖離交叉判定
        if topic_item["stance"] == "caution":
            verdict = "🛑 節目警示風險（保守觀望）"
            verdict_type = "caution"
            rank_boost = 10
        elif bias20 > 12.0:
            verdict = f"⚠️ 乖離 {bias20:+.1f}% 偏高勿追"
            verdict_type = "overheated"
            rank_boost = 15
        elif pullback:
            verdict = "🎯 黃金回測＋趨勢共鳴"
            verdict_type = "pullback"
            rank_boost = 45
        elif (trust_days >= 2 or inst_net > 500) and ma_align in ("bullish_all", "bullish_short"):
            verdict = "✅ 趨勢×法人籌碼共鳴"
            verdict_type = "confirmed"
            rank_boost = 35
        else:
            verdict = "👀 題材觀察（靜待籌碼表態）"
            verdict_type = "watch"
            rank_boost = 5

        chip_note = (
            f"投信連買 {trust_days} 日" if trust_days >= 2
            else (f"5日法人 +{inst_net:,} 張" if inst_net > 0 else "法人尚未明顯進駐")
        )
        mention_tag = "節目直接點名" if is_direct_mention else "板塊強勢代表"
        reason = f"{mention_tag}｜{topic_item['rationale'] or topic_item['topic']}（{chip_note}）"

        picks_map[code] = {
            "code": code,
            "name": name,
            "sector": sector,
            "price": price,
            "changePct": change_pct,
            "score": total_score,
            "sniperQualified": sniper_ok,
            "inRadar": in_radar,
            "theme": topic_item["topic"],
            "stance": topic_item["stance"],
            "verdict": verdict,
            "verdictType": verdict_type,
            "reason": reason,
            "trustBuyDays": trust_days,
            "instNet5d": inst_net,
            "revYoY": rev_yoy,
            "bias20": bias20,
            "newHigh60d": new_high,
            "podcastSources": topic_item["sources"],
            "_rank": rank_boost + total_score + (12 if is_direct_mention else 0) + min(15, topic_item["mentions"]),
        }

    for topic_item in hot_topics[:4]:
        # A. 先找節目直接點名的台股公司
        for comp in topic_item.get("mentionedCompanies", []):
            code = ""
            if re.fullmatch(r"\d{4}", comp):
                code = comp
            elif comp in stock_by_name:
                code = stock_by_name[comp]["code"]
            elif comp in day_by_name:
                code = day_by_name[comp][0]
            else:
                # 模糊比對（如「安碁」對應「安碁資訊」）
                for sname, sobj in stock_by_name.items():
                    if comp in sname or sname in comp:
                        code = sobj["code"]
                        break
            if code:
                _register_pick(code, topic_item, is_direct_mention=True)

        # B. 再從對應板塊找出籌碼與 V5 分數最強的前 2 檔
        basket = sector_by_id.get(topic_item["sectorId"])
        if basket:
            candidates = []
            for c in basket["codes"]:
                if c in stock_by_code:
                    sc = evaluate_v5_fn(stock_by_code[c])[0]
                    candidates.append((sc, stock_by_code[c].get("instNet5d", 0), c))
                elif c in day_map:
                    inst_n = inst_map.get(c, {}).get("instNet5d", 0)
                    candidates.append((60 + (10 if inst_n > 0 else 0), inst_n, c))
            candidates.sort(reverse=True)
            added = 0
            for _, _, c in candidates:
                if c not in picks_map:
                    _register_pick(c, topic_item, is_direct_mention=False)
                    added += 1
                    if added >= 2:
                        break

    synthesized_picks = sorted(picks_map.values(), key=lambda x: x["_rank"], reverse=True)[:8]
    for p in synthesized_picks:
        p.pop("_rank", None)

    return {
        "hotTopics": hot_topics,
        "synthesizedPicks": synthesized_picks,
    }
