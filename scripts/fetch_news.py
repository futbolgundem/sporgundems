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
    "Kenan Karaman",
]

TURKISH_CLUBS = [
    "galatasaray", "fenerbahce", "fenerbahçe", "besiktas", "beşiktaş",
    "trabzonspor", "basaksehir", "başakşehir", "samsunspor", "super lig", "süper lig",
]

PLAYER_QUERY_CORE = (
    '("Arda Guler" OR "Kenan Yildiz" OR "Hakan Calhanoglu" OR "Ferdi Kadioglu" '
    'OR "Orkun Kokcu" OR "Kerem Akturkoglu" OR "Can Uzun" OR "Zeki Celik" '
    'OR "Merih Demiral" OR "Enes Unal" OR "Altay Bayindir" OR "Eren Dinkci")'
)

RSS_FEEDS = [
    ("Google Alerts / Türkler", "https://www.google.com/alerts/feeds/11259917412564878129/9505686691127749670"),
    (
        "Google News / Almanya (Bundesliga)",
        "https://news.google.com/rss/search?q=(Bundesliga+OR+Can+Uzun+OR+Salih+Ozcan+OR+Eren+Dinkci+OR+Kenan+Karaman)+fussball+-basketball+-wetten+-quoten&hl=de&gl=DE&ceid=DE:de",
    ),
    (
        "Google News / Türkler (EN)",
        f"https://news.google.com/rss/search?q={urllib.parse.quote(PLAYER_QUERY_CORE)}+football+-basketball+-NBA+-quiz+-betting+-odds+-stream+-highlights&hl=en-US&gl=US&ceid=US:en",
    ),
    (
        "Google News / Türkler (ES)",
        f"https://news.google.com/rss/search?q={urllib.parse.quote(PLAYER_QUERY_CORE)}+futbol+-baloncesto+-apuestas+-cuotas&hl=es&gl=ES&ceid=ES:es",
    ),
    (
        "Google News / Türkler (IT)",
        f"https://news.google.com/rss/search?q={urllib.parse.quote(PLAYER_QUERY_CORE)}+calcio+-basket+-quote+-scommesse&hl=it&gl=IT&ceid=IT:it",
    ),
    (
        "Google News / Türkler (DE)",
        f"https://news.google.com/rss/search?q={urllib.parse.quote(PLAYER_QUERY_CORE)}+fussball+-basketball+-wetten+-quoten&hl=de&gl=DE&ceid=DE:de",
    ),
    (
        "Google News / Kulüpler Avrupa",
        "https://news.google.com/rss/search?q=(Galatasaray+OR+Fenerbahce+OR+Besiktas+OR+Trabzonspor)+AND+(Champions+League+OR+Europa+League+OR+Conference+League+OR+UEFA+OR+Europe)+football+-basketball+-NBA+-betting+-odds+-stream&hl=en-US&gl=US&ceid=US:en",
    ),
    (
        "Google News / Fransa (Ligue 1)",
        "https://news.google.com/rss/search?q=(Ligue+1+OR+PSG+OR+OM+OR+Lyon+OR+transfert)+football+-basketball+-paris+-cotes&hl=fr&gl=FR&ceid=FR:fr",
    ),
    (
        "Google News / Portekiz",
        "https://news.google.com/rss/search?q=(Liga+Portugal+OR+Benfica+OR+Porto+OR+Sporting+OR+transferencia)+futebol+-basquetebol&hl=pt-PT&gl=PT&ceid=PT:pt-150",
    ),
    (
        "Google News / Arjantin",
        "https://news.google.com/rss/search?q=(Liga+Profesional+OR+River+Plate+OR+Boca+Juniors+OR+mercado+de+pases)+futbol+-basquet+-apuestas&hl=es-419&gl=AR&ceid=AR:es-419",
    ),
    (
        "Google News / Brezilya",
        "https://news.google.com/rss/search?q=(Brasileirao+OR+Flamengo+OR+Palmeiras+OR+transferencia)+futebol+-basquete+-apostas&hl=pt-BR&gl=BR&ceid=BR:pt-419",
    ),
    (
        "Google News / Meksika",
        "https://news.google.com/rss/search?q=(Liga+MX+OR+America+OR+Monterrey+OR+fichajes)+futbol+-basquetbol+-apuestas&hl=es-419&gl=MX&ceid=MX:es-419",
    ),
    ("MARCA / İspanya", "https://e00-marca.uecdn.es/rss/futbol.xml"),
    ("RTVE / İspanya", "https://api2.rtve.es/rss/deportes_futbol.xml"),
    ("La Gazzetta / İtalya", "https://www.gazzetta.it/dynamic-feed/rss/section/Calcio.xml"),
    ("BBC Sport / İngiltere", "https://feeds.bbci.co.uk/sport/football/rss.xml"),
    ("Sky Sports / İngiltere", "https://www.skysports.com/rss/11095"),
]

DATA_PATH = "data/news.json"
MAX_ITEMS = 60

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
    "watch live", "live stream", "free stream", "how to watch", "highlights",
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
    "milan", "bayern", "galatasaray", "fenerbahçe", "beşiktaş", "trabzonspor", "maç",
}

FOREIGN_WORDS_RE = re.compile(
    r"\b("
    r"the|and|with|from|after|into|over|thrash|late|point|ahead|live|report|update|paper|talk|"
    r"el|la|los|las|del|con|por|para|tras|ante|contra|de|en|un|una|unos|unas|y|su|sus|al|"
    r"o|os|as|do|da|dos|das|no|na|nos|nas|com|em|um|uma|para|por|ao|aos|pelo|pela|será|sera|legislacao|legislação|"
    r"der|die|das|und|für|fur|mit|von|nach|auf|im|bei|erlöst|erloest|umjubelte|"
    r"il|lo|gli|le|dei|degli|delle|per|nel|nella|"
    r"le|les|des|du|au|aux|pour|avec|dans|sur|apres|après"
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
    if not re.search(r"[ğüşıöçĞÜŞİÖÇ]", t) and re.search(r"[a-zA-Z]{4,}", t):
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
                time.sleep(0.08)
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
        return "Dış Basında Türkler"
    if any(_normalize_ascii(c) in blob for c in TURKISH_CLUBS):
        return "Kulüplerimiz Avrupa'da"
    if any(k in blob for k in [
        "transfer", "sozlesme", "kiralik", "bonservis", "contract", "loan",
        "deal", "fichajes", "mercado", "transfert", "transferencia",
    ]):
        return "Transfer Radarı"
    return "Dünya Futbol Gündemi"


def is_hallucinated_club_transfer(title: str, source: str) -> bool:
    low = (title or "").lower()
    is_foreign_outlet = any(k in (source or "").lower() for k in ["bbc", "sky", "rtve", "marca", "espn", "gazzetta"])
    if is_foreign_outlet and any(c in low for c in ["trabzonspor", "galatasaray", "fenerbahçe", "fenerbahce", "beşiktaş", "besiktas"]):
        if any(k in low for k in ["satmayı kabul", "transfer", "anlaştı", "imza"]):
            return True
    return False


def classify_tone(title: str, summary: str) -> str:
    blob = f"{title} {summary}".lower()
    if any(k in blob for k in ["ceza", "kovuldu", "kriz", "sakat", "yenilgi", "ban", "sack", "crisis", "injury", "defeat"]):
        return "Eleştirel"
    if any(k in blob for k in ["galibiyet", "anlaşma", "övgü", "rekor", "şampiyon", "win", "wins", "deal", "praise", "record"]):
        return "Olumlu"
    return "Nötr"


def parse_date(raw: str) -> str:
    tr_tz = timezone(timedelta(hours=3))
    if raw:
        try:
            dt = parsedate_to_datetime(raw)
            return dt.astimezone(tr_tz).strftime("%Y-%m-%d %H:%M")
        except Exception:
            pass
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            return dt.astimezone(tr_tz).strftime("%Y-%m-%d %H:%M")
        except Exception:
            pass
    return datetime.now(tr_tz).strftime("%Y-%m-%d %H:%M")


def build_bullets(summary: str, title_tr: str, outlet: str, category: str) -> list[str]:
    base = summary if summary and summary.lower() != title_tr.lower() else ""
    parts = [p.strip(" -•") for p in re.split(r"(?<=[.!?])\s+|\s+-\s+", base) if len(p.strip()) > 20]
    bullets = []
    for p in parts:
        tr_p = translate_strict(p)
        if tr_p and not needs_translation(tr_p) and tr_p.lower() != title_tr.lower() and tr_p not in bullets:
            bullets.append(tr_p)
        if len(bullets) == 2:
            break
    if not bullets:
        kaynak = outlet or "dış basın"
        bullets = [
            f"{kaynak} haberinde öne çıkan başlık: {title_tr}.",
            f"{category} başlığı altında kulüp, kadro ve maç gündemine yansıyan detaylar izleniyor.",
        ]
    return bullets


def extract_entries(root: ET.Element) -> list[tuple[str, str, str, str, str]]:
    entries = []
    for node in root.findall(".//item")[:8]:
        title = clean_html(node.findtext("title") or "")
        link = (node.findtext("link") or "").strip()
        raw_desc = node.findtext("description") or ""
        desc = clean_html(raw_desc)
        pub = (node.findtext("pubDate") or "").strip()
        img = extract_rss_image(node, raw_desc)
        if title and link:
            entries.append((title, link, desc, pub, img))
    if entries:
        return entries

    ns = {"atom": "http://www.w3.org/2005/Atom"}
    for node in root.findall(".//atom:entry", ns)[:8]:
        title = clean_html(node.findtext("atom:title", default="", namespaces=ns))
        raw_summary = (
            node.findtext("atom:content", default="", namespaces=ns)
            or node.findtext("atom:summary", default="", namespaces=ns)
        )
        summary = clean_html(raw_summary)
        pub = (
            node.findtext("atom:updated", default="", namespaces=ns)
            or node.findtext("atom:published", default="", namespaces=ns)
        ).strip()
        link = ""
        link_el = node.find("atom:link[@href]", ns)
        if link_el is not None:
            href = (link_el.attrib.get("href") or "").strip()
            m = re.search(r"[?&]url=([^&]+)", href)
            link = urllib.parse.unquote(m.group(1)) if m else href
        img = extract_rss_image(node, raw_summary)
        if title and link:
            entries.append((title, link, summary, pub, img))
    return entries


def fetch_feed(source: str, url: str, og_budget: list[int]) -> list[dict]:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 SporGundemBot/1.0"})
    with urllib.request.urlopen(req, timeout=12) as resp:
        xml_bytes = resp.read()

    root = ET.fromstring(xml_bytes)
    items = []
    for title_raw, link, desc_raw, pub_raw, rss_img in extract_entries(root):
        if is_blocked_item(f"{title_raw} {desc_raw} {link}", source, link):
            continue
        core_title, outlet = split_title_and_outlet(title_raw)
        title_tr = translate_strict(core_title)
        if not title_tr or needs_translation(title_tr):
            continue
        if is_hallucinated_club_transfer(title_tr, source):
            continue
        outlet_tr = polish_tr(outlet) if outlet else source
        cat = classify_category(f"{title_raw} {title_tr}", desc_raw, source)
        bullets = build_bullets(desc_raw, title_tr, outlet_tr, cat)
        tone = classify_tone(f"{title_raw} {title_tr}", desc_raw)

        image = rss_img
        if not image and og_budget[0] > 0:
            og_budget[0] -= 1
            image = fetch_og_image(link)

        items.append({
            "id": hashlib.sha256(link.encode("utf-8")).hexdigest()[:16],
            "title": title_tr,
            "outlet": outlet_tr,
            "category": cat,
            "source": source,
            "tone": tone,
            "published_at": parse_date(pub_raw),
            "image": image,
            "bullets": bullets,
            "context": f"{outlet_tr} üzerinden derlenen dış basın özeti; tam metin için kaynak bağlantısına geçin.",
            "url": link,
        })
    return items


def sanitize_existing(loaded: list) -> list[dict]:
    cleaned = []
    for x in loaded:
        if not isinstance(x, dict) or x.get("source") == "SporGündem / Test":
            continue
        url = x.get("url", "")
        source = x.get("source", "")
        blob = f"{url} {x.get('title','')} {x.get('outlet','')} {' '.join(x.get('bullets') or [])}"
        if is_blocked_item(blob, source, url):
            continue
        title_tr = x.get("title", "")
        if needs_translation(title_tr):
            tr = translate_strict(title_tr)
            if not tr or needs_translation(tr):
                continue
            title_tr = tr
        if not title_tr or is_hallucinated_club_transfer(title_tr, source):
            continue
        x["title"] = title_tr
        x["category"] = classify_category(title_tr, " ".join(x.get("bullets") or []), source)
        new_bullets = []
        for b in (x.get("bullets") or []):
            if needs_translation(b):
                tr_b = translate_strict(b)
                if tr_b and not needs_translation(tr_b):
                    new_bullets.append(tr_b)
            else:
                new_bullets.append(b)
        x["bullets"] = new_bullets or [f"{x.get('outlet') or 'Dış basın'} haberinde öne çıkan başlık: {title_tr}."]
        cleaned.append(x)
    return cleaned


def main() -> None:
    print(f"deep_translator available: {HAS_DEEP_TRANSLATOR}")
    existing = []
    if os.path.exists(DATA_PATH):
        with open(DATA_PATH, "r", encoding="utf-8") as f:
            try:
                loaded = json.load(f)
                if isinstance(loaded, list):
                    existing = sanitize_existing(loaded)
            except Exception:
                existing = []

    seen_ids = {item.get("id") for item in existing if item.get("id")}
    seen_urls = {item.get("url") for item in existing if item.get("url")}

    og_budget = [15]
    fresh = []
    for source, url in RSS_FEEDS:
        try:
            for entry in fetch_feed(source, url, og_budget):
                if entry["id"] in seen_ids or entry["url"] in seen_urls:
                    continue
                seen_ids.add(entry["id"])
                seen_urls.add(entry["url"])
                fresh.append(entry)
        except Exception as exc:
            print(f"Feed error ({source}): {exc}")

    merged = fresh + existing
    merged.sort(key=lambda x: x.get("published_at") or "", reverse=True)
    merged = merged[:MAX_ITEMS]

    os.makedirs(os.path.dirname(DATA_PATH), exist_ok=True)
    with open(DATA_PATH, "w", encoding="utf-8") as f:
        json.dump(merged, f, ensure_ascii=False, indent=2)
    print(
        f"Added {len(fresh)} new items. Total: {len(merged)}. "
        f"Translate OK: {_TRANSLATE_OK}, Fails: {_TRANSLATE_FAILS}"
    )


if __name__ == "__main__":
    main()
