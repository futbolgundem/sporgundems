import base64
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
    ("Football Italia", "Dünya Futbol Gündemi", "https://football-italia.net/feed/", "en"),
    ("BBC Sport", "Dünya Futbol Gündemi", "https://feeds.bbci.co.uk/sport/football/rss.xml", "en"),
    ("Sky Sports", "Transfer Radarı", "https://www.skysports.com/rss/12040", "en"),
    ("Gazzetta", "Dünya Futbol Gündemi", "https://www.gazzetta.it/dynamic-feed/rss/section/Calcio.xml", "it"),
    ("Google News / Kenan", "Dış Basında Türkler", "https://news.google.com/rss/search?q=Kenan+Yildiz+Juventus&hl=en-US&gl=US&ceid=US:en", "en"),
    ("Google News / Arda", "Dış Basında Türkler", "https://news.google.com/rss/search?q=Arda+Guler+Real+Madrid&hl=en-US&gl=US&ceid=US:en", "en"),
    ("Google News / Kulüpler", "Kulüplerimiz Avrupa'da", "https://news.google.com/rss/search?q=(Galatasaray+OR+Fenerbahce+OR+Besiktas+OR+Trabzonspor)+transfer&hl=en-US&gl=US&ceid=US:en", "en"),
    ("Google News / Transfer", "Transfer Radarı", "https://news.google.com/rss/search?q=football+transfer+rumours&hl=en-US&gl=US&ceid=US:en", "en"),
]

ENTITY_MAP = [
    (r"\bkenan\s+y[iı]ld[iı]z\b", "Kenan Yıldız", "Kenan Yildiz Juventus"),
    (r"\barda\s+g[uü]ler\b", "Arda Güler", "Arda Guler Real Madrid"),
    (r"\bhakan\s+[cç]alhano[gğ]lu\b", "Hakan Çalhanoğlu", "Hakan Calhanoglu Inter"),
    (r"\borkun\s+k[oö]k[cç][uü]\b", "Orkun Kökçü", "Orkun Kokcu Benfica"),
    (r"\bkerem\s+akt[uü]rko[gğ]lu\b", "Kerem Aktürkoğlu", "Kerem Akturkoglu football"),
    (r"\bferdi\s+kad[iı]o[gğ]lu\b", "Ferdi Kadıoğlu", "Ferdi Kadioglu football"),
    (r"\bcristiano\s+ronaldo\b", "Cristiano Ronaldo", "Cristiano Ronaldo football"),
    (r"\blionel\s+messi\b", "Lionel Messi", "Lionel Messi football"),
    (r"\bkylian\s+mbapp[eé]\b", "Kylian Mbappé", "Kylian Mbappe Real Madrid"),
    (r"\breal\s+madrid\b", "Real Madrid CF", "Real Madrid stadium"),
    (r"\bbarcelona\b", "FC Barcelona", "Camp Nou stadium"),
    (r"\bjuventus\b", "Juventus FC", "Juventus Stadium"),
    (r"\bac\s+milan\b|\bmilan\b", "AC Milan", "San Siro stadium"),
    (r"\binter\b", "Inter Milan", "Inter Milan football"),
    (r"\barsenal\b", "Arsenal F.C.", "Emirates Stadium"),
    (r"\bparis\s+saint-germain\b|\bpsg\b", "Paris Saint-Germain F.C.", "Parc des Princes"),
    (r"\bgalatasaray\b", "Galatasaray S.K.", "Galatasaray football"),
    (r"\bfenerbah[cç]e\b", "Fenerbahçe S.K.", "Fenerbahce football"),
    (r"\bbe[sş]ikta[sş]\b", "Beşiktaş J.K.", "Besiktas football"),
    (r"\btrabzonspor\b", "Trabzonspor", "Trabzonspor football"),
]

BAD_IMG_WORDS = (
    "funeral", "cemetery", "grave", "soldier", "military", "memorial",
    "war", "coffin", "ceremony", "cenaze", "sehit", "şehit", "asker",
    "toren", "tören", "flag", "coat_of_arms", "logo", "map",
)

BAD_MARKERS = (
    "INVALID SOURCE LANGUAGE",
    "MYMEMORY WARNING",
    "LANGPAIR=",
    "RFC3066",
)

_CACHE = {}
_POOL_CACHE = {}
_GT_FAILS = 0
_MM_FAILS = 0


def is_error_text(val: str) -> bool:
    u = (val or "").upper()
    return any(m in u for m in BAD_MARKERS)


def is_bad_image_url(url: str) -> bool:
    u = urllib.parse.unquote(url or "").lower()
    if not u or u.startswith("data:image/svg+xml"):
        return True
    return any(w in u for w in BAD_IMG_WORDS)


def clean_text(val: str) -> str:
    txt = html.unescape(val or "")
    txt = re.sub(r"<[^>]+>", " ", txt)
    return re.sub(r"\s+", " ", txt).strip()


def looks_turkish(text: str) -> bool:
    if not text:
        return True
    return bool(re.search(r"[ğüşıöçĞÜŞİÖÇ]", text))


def tr_translate(text: str, src_lang: str = "en") -> str:
    global _GT_FAILS, _MM_FAILS
    text = clean_text(text)
    if not text or is_error_text(text):
        return ""
    key = f"{src_lang}:{text}"
    if key in _CACHE:
        return _CACHE[key]

    translated = ""
    if _gt is not None and _GT_FAILS < 5:
        try:
            res = clean_text(_gt.translate(text[:3000]))
            if res and not is_error_text(res) and res.lower() != text.lower():
                translated = res
                _GT_FAILS = 0
            else:
                _GT_FAILS += 1
        except Exception:
            _GT_FAILS += 1
            time.sleep(0.3)

    if not translated and _MM_FAILS < 5:
        try:
            pair = f"{src_lang if src_lang in ('en', 'it') else 'en'}|tr"
            q = urllib.parse.quote(text[:400])
            url = f"https://api.mymemory.translated.net/get?q={q}&langpair={pair}"
            req = urllib.request.Request(url, headers={"User-Agent": "SporGundemBot/1.0"})
            with urllib.request.urlopen(req, timeout=5) as r:
                data = json.loads(r.read().decode("utf-8", errors="ignore"))
            out = clean_text(((data.get("responseData") or {}).get("translatedText") or ""))
            if out and not is_error_text(out) and out.lower() != text.lower():
                translated = out
                _MM_FAILS = 0
            else:
                _MM_FAILS += 1
        except Exception:
            _MM_FAILS += 1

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
    for enc in entry.get("enclosures") or []:
        href = (enc.get("href") or enc.get("url") or "").strip()
        if href and not is_bad_image_url(href):
            if "image" in str(enc.get("type", "")).lower() or re.search(r"\.(jpg|jpeg|png|webp)(\?|$)", href, re.I):
                return href
    for m in entry.get("media_content") or []:
        href = (m.get("url") or "").strip()
        if href and not is_bad_image_url(href):
            return href
    for t in entry.get("media_thumbnail") or []:
        href = (t.get("url") or "").strip()
        if href and not is_bad_image_url(href):
            return href
    for l in entry.get("links") or []:
        href = (l.get("href") or "").strip()
        if href and not is_bad_image_url(href):
            if str(l.get("type", "")).startswith("image/") or l.get("rel") == "enclosure":
                return href
    for field in ("summary", "description"):
        html_val = entry.get(field) or ""
        m = re.search(r'<img[^>]+src=["\']([^"\']+)["\']', html_val, re.I)
        if m:
            href = html.unescape(m.group(1)).strip()
            if href and not is_bad_image_url(href):
                return href
    return ""


def match_entity(title_text: str):
    haystack = (title_text or "").lower()
    for pattern, wiki_title, commons_query in ENTITY_MAP:
        if re.search(pattern, haystack, re.I):
            return wiki_title, commons_query
    return "", ""


def fetch_commons_pool(commons_query: str, wiki_title: str) -> list:
    cache_key = f"{commons_query}|{wiki_title}"
    if cache_key in _POOL_CACHE:
        return _POOL_CACHE[cache_key]

    pool = []
    headers = {"User-Agent": "SporGundemBot/1.0 (https://futbolgundem.github.io/sporgundems/)"}

    if commons_query:
        try:
            params = urllib.parse.urlencode({
                "action": "query",
                "generator": "search",
                "gsrnamespace": "6",
                "gsrsearch": commons_query,
                "gsrlimit": "12",
                "prop": "imageinfo",
                "iiprop": "url|mime|width",
                "iiurlwidth": "960",
                "format": "json",
            })
            url = f"https://commons.wikimedia.org/w/api.php?{params}"
            req = urllib
