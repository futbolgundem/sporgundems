import hashlib
import html
import json
import re
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
import feedparser

try:
    from deep_translator import GoogleTranslator
    _gt = GoogleTranslator(source="auto", target="tr")
except Exception:
    _gt = None

TR_TZ = timezone(timedelta(hours=3))
NOW_TR = datetime.now(TR_TZ)
NOW_STR = NOW_TR.strftime("%Y-%m-%d %H:%M")

FEEDS = [
    ("Football Italia", "Dünya Futbol Gündemi", "https://football-italia.net/feed/"),
    ("BBC Sport", "Dünya Futbol Gündemi", "https://feeds.bbci.co.uk/sport/football/rss.xml"),
    ("Sky Sports", "Transfer Radarı", "https://www.skysports.com/rss/12040"),
    ("Gazzetta", "Dünya Futbol Gündemi", "https://www.gazzetta.it/dynamic-feed/rss/section/Calcio.xml"),
    ("Google News / Kenan", "Dış Basında Türkler", "https://news.google.com/rss/search?q=Kenan+Yildiz+football&hl=en-US&gl=US&ceid=US:en"),
    ("Google News / Arda", "Dış Basında Türkler", "https://news.google.com/rss/search?q=Arda+Guler+football&hl=en-US&gl=US&ceid=US:en"),
    ("Google News / Kulüpler", "Kulüplerimiz Avrupa'da", "https://news.google.com/rss/search?q=(Galatasaray+OR+Fenerbahce+OR+Besiktas+OR+Trabzonspor)+transfer&hl=en-US&gl=US&ceid=US:en"),
    ("Google News / Transfer", "Transfer Radarı", "https://news.google.com/rss/search?q=football+transfer+rumours&hl=en-US&gl=US&ceid=US:en"),
]

_CACHE = {}


def clean_text(val: str) -> str:
    txt = html.unescape(val or "")
    txt = re.sub(r"<[^>]+>", " ", txt)
    return re.sub(r"\s+", " ", txt).strip()


def looks_turkish(text: str) -> bool:
    if not text:
        return True
    if re.search(r"[ğüşıöçĞÜŞİÖÇ]", text):
        return True
    words = set(re.findall(r"[a-zA-Z]+", text.lower()))
    tr_markers = {"ve", "ile", "icin", "icin", "icin", "sonra", "transfer", "mac", "karsi", "yeni", "rapor", "iddia", "resmi"}
    return len(words & tr_markers) >= 2


def _mymemory_tr(text: str) -> str:
    q = urllib.parse.quote(text[:450])
    url = f"https://api.mymemory.translated.net/get?q={q}&langpair=en|tr"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=8) as r:
        data = json.loads(r.read().decode("utf-8", errors="ignore"))
    out = ((data.get("responseData") or {}).get("translatedText") or "").strip()
    if out and "MYMEMORY WARNING" not in out.upper():
        return clean_text(out)
    return ""


def tr_translate(text: str) -> str:
    text = clean_text(text)
    if not text:
        return text
    if text in _CACHE:
        return _CACHE[text]

    translated = ""
    if _gt is not None:
        for attempt in range(3):
            try:
                res = _gt.translate(text[:4000])
                res = clean_text(res)
                if res and res.lower() != text.lower():
                    translated = res
                    break
            except Exception:
                time.sleep(0.8 * (attempt + 1))

    if not translated:
        try:
            res = _mymemory_tr(text)
            if res:
                translated = res
        except Exception:
            pass

    final = translated or text
    _CACHE[text] = final
    time.sleep(0.2)
    return final


def parse_pub_date(entry) -> str:
    for key in ("published", "updated"):
        raw = entry.get(key)
        if raw:
            try:
                dt = parsedate_to_datetime(raw)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt.astimezone(TR_TZ).strftime("%Y-%m-%d %H:%M")
            except Exception:
                pass
    return NOW_STR


def extract_image(entry) -> str:
    for m in entry.get("media_content") or []:
        if m.get("url"):
            return m["url"]
    for t in entry.get("media_thumbnail") or []:
        if t.get("url"):
            return t["url"]
    for l in entry.get("links") or []:
        if str(l.get("type", "")).startswith("image/") and l.get("href"):
            return l["href"]
    summary = entry.get("summary") or ""
    m = re.search(r'<img[^>]+src=["\']([^"\']+)["\']', summary)
    return m.group(1) if m else ""


def main() -> None:
    out_path = Path("data/news.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    existing_raw = []
    is_dict_format = False
    if out_path.exists():
        try:
            loaded = json.loads(out_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                is_dict_format = True
                existing_raw = loaded.get("items") or []
            elif isinstance(loaded, list):
                existing_raw = loaded
        except Exception:
            existing_raw = []

    by_url = {}
    backfilled = 0
    for item in existing_raw:
        if not isinstance(item, dict) or not item.get("url"):
            continue
        title = item.get("title") or ""
        if not looks_turkish(title):
            new_title = tr_translate(title)
            if new_title != title:
                item["title"] = new_title
                bullets =
