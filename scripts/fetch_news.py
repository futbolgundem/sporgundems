import hashlib
import html
import json
import re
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
    ("Football Italia", "Dünya Futbol Gündemi", "https://football-italia.net/feed/", "en"),
    ("BBC Sport", "Dünya Futbol Gündemi", "https://feeds.bbci.co.uk/sport/football/rss.xml", "en"),
    ("Sky Sports", "Transfer Radarı", "https://www.skysports.com/rss/12040", "en"),
    ("Gazzetta", "Dünya Futbol Gündemi", "https://www.gazzetta.it/dynamic-feed/rss/section/Calcio.xml", "it"),
    ("Google News / Kenan", "Dış Basında Türkler", "https://news.google.com/rss/search?q=Kenan+Yildiz+football&hl=en-US&gl=US&ceid=US:en", "en"),
    ("Google News / Arda", "Dış Basında Türkler", "https://news.google.com/rss/search?q=Arda+Guler+football&hl=en-US&gl=US&ceid=US:en", "en"),
    ("Google News / Kulüpler", "Kulüplerimiz Avrupa'da", "https://news.google.com/rss/search?q=(Galatasaray+OR+Fenerbahce+OR+Besiktas+OR+Trabzonspor)+transfer&hl=en-US&gl=US&ceid=US:en", "en"),
    ("Google News / Transfer", "Transfer Radarı", "https://news.google.com/rss/search?q=football+transfer+rumours&hl=en-US&gl=US&ceid=US:en", "en"),
]

_CACHE = {}
_MM_DISABLED = False

BAD_MARKERS = (
    "INVALID SOURCE LANGUAGE",
    "MYMEMORY WARNING",
    "LANGPAIR=",
    "RFC3066",
)


def is_error_text(val: str) -> bool:
    u = (val or "").upper()
    return any(m in u for m in BAD_MARKERS)


def clean_text(val: str) -> str:
    txt = html.unescape(val or "")
    txt = re.sub(r"<[^>]+>", " ", txt)
    return re.sub(r"\s+", " ", txt).strip()


def tr_translate(text: str, src_lang: str = "en") -> str:
    global _MM_DISABLED
    text = clean_text(text)
    if not text or is_error_text(text):
        return ""
    key = f"{src_lang}:{text}"
    if key in _CACHE:
        return _CACHE[key]

    translated = ""
    if _gt is not None:
        try:
            res = clean_text(_gt.translate(text[:3000]))
            if res and not is_error_text(res):
                translated = res
        except Exception:
            pass

    if not translated and not _MM_DISABLED:
        try:
            pair = f"{src_lang if src_lang in ('en', 'it') else 'en'}|tr"
            q = urllib.parse.quote(text[:400])
            url = f"https://api.mymemory.translated.net/get?q={q}&langpair={pair}"
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=4) as r:
                data = json.loads(r.read().decode("utf-8", errors="ignore"))
            out = clean_text(((data.get("responseData") or {}).get("translatedText") or ""))
            if is_error_text(out):
                _MM_DISABLED = True
                out = ""
            if out:
                translated = out
        except Exception:
            pass

    final = translated or text
    _CACHE[key] = final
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
    purged = 0
    retranslated = 0
    for item in existing_raw:
        if not isinstance(item, dict) or not item.get("url"):
            continue
        title = clean_text(item.get("title") or "")
        bullets = [clean_text(str(b)) for b in (item.get("bullets") or [])]
        if is_error_text(title) or any(is_error_text(b) for b in bullets):
            purged += 1
            continue

     is_non_tr = not re.search(r"[ğüşıöçĞÜŞİÖÇ]", title)
        if is_non_tr and retranslated < 25:
            outlet_name = str(item.get("outlet") or "").lower()
            src_lang = "it" if "gazzetta" in outlet_name else "en"
            tr_title = tr_translate(title, src_lang)
