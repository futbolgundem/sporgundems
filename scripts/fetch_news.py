import hashlib
import json
import os
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html import unescape

try:
    from deep_translator import GoogleTranslator, MyMemoryTranslator
    HAS_DEEP_TRANSLATOR = True
except Exception:
    HAS_DEEP_TRANSLATOR = False

TURKISH_PLAYERS = [
    "Arda Güler", "Arda Guler",
    "Kenan Yıldız", "Kenan Yildiz",
    "Hakan Çalhanoğlu", "Hakan Calhanoglu",
    "Ferdi Kadıoğlu", "Ferdi Kadioglu",
    "Orkun Kökçü", "Orkun Kokcu",
    "Kerem Aktürkoğlu", "Kerem Akturkoglu",
    "Barış Alper Yılmaz", "Baris Alper",
    "Yunus Akgün", "Yunus Akgun",
    "Can Uzun",
    "Zeki Çelik", "Zeki Celik",
    "Ozan Kabak",
    "Merih Demiral",
    "Enes Ünal", "Enes Unal",
    "Altay Bayındır", "Altay Bayindir",
    "Berke Özer", "Berke Ozer",
    "Eren Dinkçi", "Eren Dinkci",
    "Emirhan İlkhan", "Emirhan Ilkhan",
    "Ahmetcan Kaplan",
    "Salih Özcan", "Salih Ozcan",
    "İrfan Can Kahveci", "Cengiz Ünder", "Cengiz Under",
    "Rıdvan Yılmaz", "Ridvan Yilmaz",
    "Doğan Alemdar", "Semih Kılıçsoy",
    "Kenan Karaman", "Yusuf Yazıcı", "İsmail Yüksek", "Abdülkerim Bardakcı",
]

TURKISH_CLUBS = [
    "galatasaray", "fenerbahce", "fenerbahçe", "besiktas", "beşiktaş",
    "trabzonspor", "basaksehir", "başakşehir", "samsunspor", "super lig", "süper lig",
]

PLAYER_QUERY_CORE = (
    '("Arda Guler" OR "Arda Güler" OR "Kenan Yildiz" OR "Kenan Yıldız" '
    'OR "Hakan Calhanoglu" OR "Ferdi Kadioglu" OR "Orkun Kokcu" '
    'OR "Kerem Akturkoglu" OR "Can Uzun" OR "Zeki Celik" OR "Merih Demiral" '
    'OR "Enes Unal" OR "Altay Bayindir" OR "Eren Dinkci" OR "Semih Kilicsoy")'
)

RSS_FEEDS = [
    (
        "Google News / Arda Güler",
        "https://news.google.com/rss/search?q=(%22Arda+Guler%22+OR+%22Arda+G%C3%BCler%22)+when:2d&hl=en-US&gl=US&ceid=US:en",
    ),
    (
        "Google News / Kenan Yıldız",
        "https://news.google.com/rss/search?q=(%22Kenan+Yildiz%22+OR+%22Kenan+Y%C4%B1ld%C4%B1z%22)+when:2d&hl=en-US&gl=US&ceid=US:en",
    ),
    ("Google Alerts / Türkler", "https://www.google.com/alerts/feeds/11259917412564878129/9505686691127749670"),
    (
        "Google News / Türkler (EN)",
        f"https://news.google.com/rss/search?q={urllib.parse.quote(PLAYER_QUERY_CORE)}+when:2d&hl=en-US&gl=US&ceid=US:en",
    ),
    (
        "Google News / Türkler (ES)",
        f"https://news.google.com/rss/search?q={urllib.parse.quote(PLAYER_QUERY_CORE)}+when:2d&hl=es&gl=ES&ceid=ES:es",
    ),
    (
        "Google News / Türkler (IT)",
        f"https://news.google.com/rss/search?q={urllib.parse.quote(PLAYER_QUERY_CORE)}+when:2d&hl=it&gl=IT&ceid=IT:it",
    ),
    (
        "Google News / Türkler (DE)",
        f"https://news.google.com/rss/search?q={urllib.parse.quote(PLAYER_QUERY_CORE)}+when:2d&hl=de&gl=DE&ceid=DE:de",
    ),
    ("Football Italia", "https://football-italia.net/feed/"),
    (
        "Google News / Kulüpler Avrupa",
        "https://news.google.com/rss/search?q=(Galatasaray+OR+Fenerbahce+OR+Besiktas+OR+Trabzonspor)+AND+(Champions+League+OR+Europa+League+OR+Conference+League+OR+UEFA+OR+transfer)+when:2d&hl=en-US&gl=US&ceid=US:en",
    ),
    (
        "Google News / Almanya (Bundesliga)",
        "https://news.google.com/rss/search?q=(Bundesliga+OR+Can+Uzun+OR+Salih+Ozcan+OR+Eren+Dinkci+OR+Kenan+Karaman)+fussball+when:2d&hl=de&gl=DE&ceid=DE:de",
    ),
    (
        "Google News / Fransa (Ligue 1)",
        "https://news.google.com/rss/search?q=(Ligue+1+OR+PSG+OR+OM+OR+Lyon+OR+transfert)+football+when:2d&hl=fr&gl=FR&ceid=FR:fr",
    ),
    (
        "Google News / Portekiz",
        "https://news.google.com/rss/search?q=(Liga+Portugal+OR+Benfica+OR+Porto+OR+Sporting+OR+transferencia)+futebol+when:2d&hl=pt-PT&gl=PT&ceid=PT:pt-150",
    ),
    (
        "Google News / Arjantin",
        "https://news.google.com/rss/search?q=(Liga+Profesional+OR+River+Plate+OR+Boca+Juniors+OR+mercado+de+pases)+futbol+when:2d&hl=es-419&gl=AR&ceid=AR:es-419",
    ),
    (
        "Google News / Brezilya",
        "https://news.google.com/rss/search?q=(Brasileirao+OR+Flamengo+OR+Palmeiras+OR+transferencia)+futebol+when:2d&hl=pt-BR&gl=BR&ceid=BR:pt-419",
    ),
    (
        "Google News / Meksika",
        "https://news.google.com/rss/search?q=(Liga+MX+OR+America+OR+Monterrey+OR+fichajes)+futbol+when:2d&hl=es-419&gl=MX&ceid=MX:es-419",
    ),
    ("MARCA / İspanya", "https://e00-marca.uecdn.es/rss/futbol.xml"),
    ("RTVE / İspanya", "https://api2.rtve.es/rss/deportes_futbol.xml"),
    ("La Gazzetta / İtalya", "https://www.gazzetta.it/dynamic-feed/rss/section/Calcio.xml"),
    ("BBC Sport / İngiltere", "https://feeds.bbci.co.uk/sport/football/rss.xml"),
    ("Sky Sports / İngiltere", "https://www.skysports.com/rss/11095"),
]

DATA_PATH = "data/news.json"
MAX_ITEMS = 100

BLOCKED_DOMAINS = {
    "tff.org", "footballparadise.com", "talkbasket.net",
    "youtube.com", "youtu.be", "tiktok.com", "instagram.com", "x.com", "twitter.com",
}

BLOCKED_URL_PATTERNS = (
    "/player/", "/players/", "/player-profile", "/oyuncu-detay", "/squad/",
    "/stats/", "/statistics/", "/games/", "/quizzes/", "/quiz/", "who-am-i",
    "/live/", "/live-scores", "/watch/", "/video/", "/highlights/", "/betting/", "/odds/",
)

BLOCKED_WORDS = {
    "player profile", "market value", "date of birth", "preferred foot",
    "contract expires", "appearances", "goals and assists", "career stats",
    "canlı!", "canlı izle", "canlı yayın", "canlı anlatım", "canlı skor", "canlı maç",
    "watch live", "live stream", "free stream", "how to watch",
    "iddia", "iddaa", "bahis", "oran", "oranlar", "kupon", "betting", "odds", "casino",
    "quiz", "testleri", "crossword", "fantasy",
    "basketball", "basketbol", "nba", "euroleague", "tennis", "formula 1", "ufc", "boxing",
    "kaza", "tahliye", "duruşma", "mahkeme", "deprem", "yangın", "seçim", "meclis",
}

FOOTBALL_SIGNALS = {
    "football", "soccer", "futbol", "fussball", "calcio", "goal", "gol", "transfer",
    "uefa", "fifa", "champions league", "europa league", "conference league",
    "premier league", "la liga", "serie a", "bundesliga", "ligue 1", "süper lig",
    "real madrid", "barcelona", "juventus", "inter", "arsenal", "liverpool", "manchester",
    "milan", "bayern", "psg", "paris", "galatasaray", "fenerbahçe", "beşiktaş", "trabzonspor", "maç",
}

FOREIGN_WORDS_RE = re.compile(
    r"\b("
    r"the|and|with|from|after|into|over|thrash|late|point|ahead|live|report|update|paper|talk|"
    r"los|las|del|con|por|para|tras|ante|contra|unos|unas|"
    r"dos|das|nos|nas|com|pelo|pela|será|sera|legislacao|legislação|"
    r"der|die|das|und|für|fur|mit|von|nach|auf|erlöst|erloest|umjubelte|"
    r"gli|degli|delle|nel|nella|"
    r"les|des|du|au|aux|pour|avec|dans|apres|après"
    r")\b",
    re.IGNORECASE,
)

TURKISH_MARKERS_RE = re.compile(
    r"\b("
    r"ve|ile|için|bir|bu|da|de|olarak|sonra|önce|karşı|maç|maçı|gol|galibiyet|yenilgi|"
    r"teknik|direktör|kulüp|haberinde|transfer|sözleşme|kadro|sezon|şampiyonlar|ligi|"
    r"penaltı|asist|puan|kupa|açıkladı|duyurdu|iddia|hazırlık|milli|takım"
    r")\b",
    re.IGNORECASE,
)

_TRANSLATE_CACHE = {}
_TRANSLATE_OK = 0
_TRANSLATE_FAILS = 0


def clean_html(text: str) -> str:
    text = unescape(text or "")
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def is_blocked_item(text: str, source: str = "", url: str = "") -> bool:
    low = (text or "").lower()
    low_url = (url or "").lower()
    if any(dom in low_url for dom in BLOCKED_DOMAINS):
        return True
    if any(pat in low_url for pat in BLOCKED_URL_PATTERNS):
        return True
    if any(w in low for w in BLOCKED_WORDS):
        return True
    if re.search(r"\b(canlı|live)\b.*\b(takip|skor|izle|yayın|anlatım|tracker|stream)\b", low):
        return True
    if "Alerts" in source and not any(sig in low for sig in FOOTBALL_SIGNALS):
        return True
    return False


def split_title_and_outlet(title: str) -> tuple[str, str]:
    cleaned = clean_html(title)
    m = re.match(r"^(.*?)\s+(?:[-–—]|\|)\s+([^–—|\-]{2,40})$", cleaned)
    if m:
        candidate = m.group(2).strip()
        if "?" not in candidate and "!" not in candidate and len(candidate.split()) <= 4:
            return m.group(1).strip(), candidate
    m2 = re.match(r"^(.*?)\s+(LIGablatt|Marca|AS|Mundo Deportivo|Sky Sports|BBC Sport|Goal|ESPN)$", cleaned)
    if m2:
        return m2.group(1).strip(), m2.group(2).strip()
    return cleaned, ""


def polish_tr(text: str) -> str:
    replacements = [
        (r"\bManchester Utd\b", "Manchester United"),
        (r"\bSpurs\b", "Tottenham"),
        (r"\bLa Liga\b", "LaLiga"),
        (r"\bChampions League\b", "Şampiyonlar Ligi"),
        (r"\bEuropa League\b", "Avrupa Ligi"),
        (r"\bConference League\b", "Konferans Ligi"),
        (r"\bArda Guler\b", "Arda Güler"),
        (r"\bKenan Yildiz\b", "Kenan Yıldız"),
        (r"\bHakan Calhanoglu\b", "Hakan Çalhanoğlu"),
        (r"\bFerdi Kadioglu\b", "Ferdi Kadıoğlu"),
        (r"\bOrkun Kokcu\b", "Orkun Kökçü"),
    ]
    out = text
    for pattern, repl in replacements:
        out = re.sub(pattern, repl, out, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", out).strip()


def needs_translation(text: str) -> bool:
    t = (text or "").strip()
    if len(t) < 4:
        return False
    if FOREIGN_WORDS_RE.search(t):
        return True
    if re.search(r"[ãõçáéíóúàèìòùâêîôû]", t, flags=re.IGNORECASE) and not TURKISH_MARKERS_RE.search(t):
        return True
    if TURKISH_MARKERS_RE.search(t):
        return False
    if not re.search(r"[ğüşıöçĞÜŞİÖÇ]", t) and re.search(r"[a-zA-Z]{5,}", t):
        return True
    return False


def _deep_google_tr(text: str) -> str:
    if not HAS_DEEP_TRANSLATOR:
        return ""
    for src in ("auto", "pt", "es", "en", "it", "de", "fr"):
        try:
            out = (GoogleTranslator(source=src, target="tr").translate(text[:900]) or "").strip()
            if out and out.lower() != text.lower():
                return out
        except Exception:
            continue
    return ""


def _gtx_tr(text: str) -> str:
    q = urllib.parse.quote(text[:800])
    url = f"https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl=tr&dt=t&q={q}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=6) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if isinstance(data, list) and data and isinstance(data[0], list):
        return "".join(part[0] for part in data[0] if part and part[0]).strip()
    return ""


def _deep_mymemory_tr(text: str) -> str:
    if not HAS_DEEP_TRANSLATOR:
        return ""
    return (MyMemoryTranslator(source="autodetect", target="tr-TR").translate(text[:450]) or "").strip()


def translate_strict(text: str) -> str | None:
    global _TRANSLATE_OK, _TRANSLATE_FAILS
    text = (text or "").strip()
    if not text:
        return ""
    if text in _TRANSLATE_CACHE:
        return _TRANSLATE_CACHE[text]
    if not needs_translation(text):
        res = polish_tr(text)
        _TRANSLATE_CACHE[text] = res
        return res

    for fn, label in (
        (_gtx_tr, "gtx"),
        (_deep_google_tr, "deep_google"),
        (_deep_mymemory_tr, "deep_mymemory"),
    ):
        try:
            out = fn(text)
            if out and out.lower() != text.lower():
                time.sleep(0.06)
                res = polish_tr(out)
                _TRANSLATE_CACHE[text] = res
                _TRANSLATE_OK += 1
                return res
        except Exception as exc:
            if _TRANSLATE_FAILS < 5:
                print(f"Translate {label} error: {exc}")

    _TRANSLATE_FAILS += 1
    _TRANSLATE_CACHE[text] = None
    return None


def extract_rss_image(node: ET.Element, raw_html: str = "") -> str:
    for el in node.iter():
        tag = el.tag.lower()
        if tag.endswith("thumbnail") or tag.endswith("content"):
            url = (el.attrib.get("url") or "").strip()
            if url.startswith("http") and (
                "image" in el.attrib.get("type", "image")
                or any(ext in url.lower() for ext in [".jpg", ".jpeg", ".png", ".webp"])
            ):
                return url
        if tag.endswith("enclosure"):
            url = (el.attrib.get("url") or "").strip()
            if url.startswith("http") and "image" in el.attrib.get("type", ""):
                return url
    if raw_html:
        m = re.search(r'<img[^>]+src=["\'](https?://[^"\']+)["\']', raw_html, flags=re.IGNORECASE)
        if m:
            return m.group(1).strip()
    return ""


def fetch_og_image(article_url: str) -> str:
    if not article_url or "news.google.com" in article_url:
        return ""
    try:
        req = urllib.request.Request(article_url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=2) as resp:
            html = resp.read(24576).decode("utf-8", errors="ignore")
        m = re.search(
            r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\'](https?://[^"\']+)["\']',
            html,
            flags=re.IGNORECASE,
        )
        return m.group(1).strip() if m else ""
    except Exception:
        return ""


def _normalize_ascii(s: str) -> str:
    table = str.maketrans("ğüşıöçĞÜŞİÖÇ", "gusiocGUSIOC")
    return (s or "").translate(table).lower()


def classify_category(title: str, summary: str, source: str) -> str:
    blob = _normalize_ascii(f"{title} {summary}")
    if any(_normalize_ascii(p) in blob for p in TURKISH_PLAYERS):
        return "Dünya Futbol Gündemi"


def _norm_key_text(text: str) -> str:
    t = re.sub(r"\s*[-–|]\s*[^-–|]{2,40}$", "", (text or "").strip()).lower()
    t = re.sub(r"[^a-z0-9çğıöşü\s]", " ", t)
    stop = {"ve", "ile", "icin", "için", "the", "a", "an", "of", "to", "in", "on", "de", "la", "el", "y", "por", "para", "haber", "özeti", "son", "dakika"}
    toks = [w for w in t.split() if len(w) > 1 and w not in stop]
    return " ".join(sorted(set(toks))[:8])

def story_key(item: dict) -> str:
    base = _norm_key_text(item.get("title", ""))
    return hashlib.md5((base or item.get("url", "")).encode("utf-8")).hexdigest()[:12]

def is_valid_tr_text(text: str) -> bool:
    t = (text or "").strip()
    if len(t) < 8:
        return False
    low = t.lower()
    # İngilizce/İspanyolca/İtalyanca/Fransızca kalıpları yakala
    foreign_words = re.findall(
        r"\b(the|and|for|with|from|after|el|la|los|las|del|por|para|con|il|lo|gli|che|per|una|transfer|fc|united|city|vs|live|goal|news)\b",
        low,
    )
    if len(foreign_words) >= 1:
        return False
    # Türkçe karakter veya yaygın Türkçe spor kelimesi yoksa yabancı say
    has_tr_char = bool(re.search(r"[çğıöşüÇĞİÖŞÜ]", t))
    tr_hints = (
        " transfer", " gol", " maç", " lig", " takım", " teknik", " direktör",
        " sarı", " kırmızı", " kart", " resmi", " açıklandı", " iddiası",
        " gündem", " son dakika", " kadro", " milli", " fenerbahçe",
        " galatasaray", " beşiktaş", " trabzonspor",
    )
    has_tr_hint = any(h in f" {low} " for h in tr_hints)
    return has_tr_char or has_tr_hint


def cluster_and_filter_items(items: list) -> list:
    clusters = {}
    for raw in items:
        title = (raw.get("title") or "").strip()
        if not is_valid_tr_text(title):
            continue
        norm_title = _norm_key_text(title)
        # Kısa anahtar üzerinden aynı haberi birleştir (URL farkını yok say)
        k = hashlib.md5(norm_title.encode("utf-8")).hexdigest()[:12] if norm_title else story_key(raw)
        if k not in clusters:
            entry = dict(raw)
            entry["sources"] = [raw.get("outlet") or raw.get("source") or "Kaynak"]
            clusters[k] = entry
        else:
            cur = clusters[k]
            src = raw.get("outlet") or raw.get("source")
            if src and src not in cur["sources"]:
                cur["sources"].append(src)
            if not cur.get("image") and raw.get("image"):
                cur["image"] = raw["image"]
            if (raw.get("published_at") or "") > (cur.get("published_at") or ""):
                cur["published_at"] = raw["published_at"]
    return list(clusters.values())

def _parse_pub_date_tr(raw_date: str, fallback_tr: datetime) -> str:
    if raw_date:
        try:
            dt = parsedate_to_datetime(raw_date)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            tr_dt = dt.astimezone(timezone(timedelta(hours=3)))
            return tr_dt.strftime("%Y-%m-%d %H:%M")
        except Exception:
            pass
    return fallback_tr.strftime("%Y-%m-%d %H:%M")


def _fetch_single_feed(source_name: str, url: str, now_tr: datetime) -> list[dict]:
    items = []
    try:
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": "Mozilla/5.0 (compatible; SporGundemBot/1.0)",
                "Accept": "application/rss+xml, application/xml, text/xml, */*",
            },
        )
        with urllib.request.urlopen(req, timeout=12) as resp:
            xml_bytes = resp.read()
        root = ET.fromstring(xml_bytes)
    except Exception as exc:
        print(f"[FEED ERR] {source_name}: {exc}")
        return items

    entries = root.findall(".//item")
    if not entries:
        entries = root.findall(".//{http://www.w3.org/2005/Atom}entry")

    for node in entries[:25]:
        title_el = node.find("title")
        if title_el is None:
            title_el = node.find("{http://www.w3.org/2005/Atom}title")
        raw_title = (title_el.text if title_el is not None else "") or ""

        link = ""
        link_el = node.find("link")
        if link_el is not None:
            link = (link_el.text or link_el.attrib.get("href") or "").strip()
        if not link:
            atom_link = node.find("{http://www.w3.org/2005/Atom}link")
            if atom_link is not None:
                link = (atom_link.attrib.get("href") or "").strip()

        desc_el = node.find("description")
        if desc_el is None:
            desc_el = node.find("summary")
        if desc_el is None:
            desc_el = node.find("{http://www.w3.org/2005/Atom}summary")
        raw_desc = (desc_el.text if desc_el is not None else "") or ""

        pub_el = node.find("pubDate")
        if pub_el is None:
            pub_el = node.find("{http://www.w3.org/2005/Atom}updated")
        raw_pub = (pub_el.text if pub_el is not None else "") or ""

        clean_title, outlet = split_title_and_outlet(raw_title)
        clean_summary = clean_html(raw_desc)[:320]
        if not clean_title or is_blocked_item(f"{clean_title} {clean_summary}", source_name, link):
            continue

        tr_title = translate_strict(clean_title)
        if not tr_title:
            continue
        tr_summary = translate_strict(clean_summary) if clean_summary else ""
        if tr_summary is None:
            tr_summary = clean_summary

        image = extract_rss_image(node, raw_desc) or fetch_og_image(link)
        pub_tr = _parse_pub_date_tr(raw_pub, now_tr)

        items.append(
            {
                "title": tr_title,
                "summary": tr_summary or "",
                "url": link,
                "source": source_name,
                "outlet": outlet or source_name,
                "image": image,
                "published_at": pub_tr,
            }
        )

    print(f"[FEED OK] {source_name}: {len(items)} item")
    return items


def main() -> None:
    tr_tz = timezone(timedelta(hours=3))
    now_tr = datetime.now(tr_tz)

    all_items = []
    for name, url in RSS_FEEDS:
        all_items.extend(_fetch_single_feed(name, url, now_tr))

    print(f"[FETCH TOTAL] raw={len(all_items)} tr_ok={_TRANSLATE_OK} tr_fail={_TRANSLATE_FAILS}")

    filtered = cluster_and_filter_items(all_items)
    filtered.sort(key=lambda x: x.get("published_at") or "", reverse=True)
    filtered = filtered[:MAX_ITEMS]

    os.makedirs(os.path.dirname(DATA_PATH), exist_ok=True)
    payload = {
        "updated_at": now_tr.strftime("%Y-%m-%d %H:%M"),
        "timezone": "Europe/Istanbul (+03:00)",
        "count": len(filtered),
        "items": filtered,
    }
    with open(DATA_PATH, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(f"[SAVED] {DATA_PATH} items={len(filtered)} updated_at={payload['updated_at']}")


if __name__ == "__main__":
    main()
