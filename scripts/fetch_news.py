import hashlib, json, os, re, time, urllib.parse, urllib.request, xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html import unescape

try:
    from deep_translator import GoogleTranslator, MyMemoryTranslator
    HAS_DEEP_TRANSLATOR = True
except Exception:
    HAS_DEEP_TRANSLATOR = False

TURKISH_PLAYERS = [
    "Arda Güler", "Arda Guler", "Kenan Yıldız", "Kenan Yildiz", "Hakan Çalhanoğlu", "Hakan Calhanoglu",
    "Ferdi Kadıoğlu", "Ferdi Kadioglu", "Orkun Kökçü", "Orkun Kokcu", "Kerem Aktürkoğlu", "Kerem Akturkoglu",
    "Barış Alper Yılmaz", "Baris Alper", "Yunus Akgün", "Yunus Akgun", "Can Uzun", "Zeki Çelik", "Zeki Celik",
    "Ozan Kabak", "Merih Demiral", "Enes Ünal", "Enes Unal", "Altay Bayındır", "Altay Bayindir",
    "Berke Özer", "Berke Ozer", "Eren Dinkçi", "Eren Dinkci", "Salih Özcan", "Salih Ozcan", "Semih Kılıçsoy",
]
TURKISH_CLUBS = ["galatasaray", "fenerbahce", "fenerbahçe", "besiktas", "beşiktaş", "trabzonspor", "süper lig", "super lig"]
PLAYER_QUERY_CORE = '("Arda Guler" OR "Arda Güler" OR "Kenan Yildiz" OR "Kenan Yıldız" OR "Hakan Calhanoglu" OR "Ferdi Kadioglu" OR "Orkun Kokcu" OR "Kerem Akturkoglu" OR "Can Uzun" OR "Zeki Celik" OR "Merih Demiral" OR "Enes Unal" OR "Altay Bayindir" OR "Eren Dinkci")'

RSS_FEEDS = [
    ("Google News / Arda Güler", "https://news.google.com/rss/search?q=(%22Arda+Guler%22+OR+%22Arda+G%C3%BCler%22)+when:2d&hl=en-US&gl=US&ceid=US:en"),
    ("Google News / Kenan Yıldız", "https://news.google.com/rss/search?q=(%22Kenan+Yildiz%22+OR+%22Kenan+Y%C4%B1ld%C4%B1z%22)+when:2d&hl=en-US&gl=US&ceid=US:en"),
    ("Google Alerts / Türkler", "https://www.google.com/alerts/feeds/11259917412564878129/9505686691127749670"),
    ("Google News / Türkler (EN)", f"https://news.google.com/rss/search?q={urllib.parse.quote(PLAYER_QUERY_CORE)}+when:2d&hl=en-US&gl=US&ceid=US:en"),
    ("Google News / Türkler (ES)", f"https://news.google.com/rss/search?q={urllib.parse.quote(PLAYER_QUERY_CORE)}+when:2d&hl=es&gl=ES&ceid=ES:es"),
    ("Google News / Türkler (IT)", f"https://news.google.com/rss/search?q={urllib.parse.quote(PLAYER_QUERY_CORE)}+when:2d&hl=it&gl=IT&ceid=IT:it"),
    ("Google News / Türkler (DE)", f"https://news.google.com/rss/search?q={urllib.parse.quote(PLAYER_QUERY_CORE)}+when:2d&hl=de&gl=DE&ceid=DE:de"),
    ("Football Italia", "https://football-italia.net/feed/"),
    ("Google News / Kulüpler", "https://news.google.com/rss/search?q=(Galatasaray+OR+Fenerbahce+OR+Besiktas+OR+Trabzonspor)+AND+(Champions+League+OR+Europa+League+OR+UEFA+OR+transfer)+when:2d&hl=en-US&gl=US&ceid=US:en"),
    ("Google News / Fransa", "https://news.google.com/rss/search?q=(Ligue+1+OR+PSG+OR+transfert)+football+when:2d&hl=fr&gl=FR&ceid=FR:fr"),
    ("Google News / Portekiz", "https://news.google.com/rss/search?q=(Liga+Portugal+OR+Benfica+OR+Porto+OR+Sporting)+futebol+when:2d&hl=pt-PT&gl=PT&ceid=PT:pt-150"),
    ("Google News / Arjantin", "https://news.google.com/rss/search?q=(River+Plate+OR+Boca+Juniors+OR+Liga+Profesional)+futbol+when:2d&hl=es-419&gl=AR&ceid=AR:es-419"),
    ("Google News / Brezilya", "https://news.google.com/rss/search?q=(Brasileirao+OR+Flamengo+OR+Palmeiras)+futebol+when:2d&hl=pt-BR&gl=BR&ceid=BR:pt-419"),
    ("Google News / Meksika", "https://news.google.com/rss/search?q=(Liga+MX+OR+America+OR+Monterrey)+futbol+when:2d&hl=es-419&gl=MX&ceid=MX:es-419"),
    ("MARCA / İspanya", "https://e00-marca.uecdn.es/rss/futbol.xml"),
    ("RTVE / İspanya", "https://api2.rtve.es/rss/deportes_futbol.xml"),
    ("La Gazzetta / İtalya", "https://www.gazzetta.it/dynamic-feed/rss/section/Calcio.xml"),
    ("BBC Sport / İngiltere", "https://feeds.bbci.co.uk/sport/football/rss.xml"),
    ("Sky Sports / İngiltere", "https://www.skysports.com/rss/11095"),
]

DATA_PATH = "data/news.json"
MAX_ITEMS = 100
BLOCKED_DOMAINS = {"tff.org", "footballparadise.com", "talkbasket.net", "youtube.com", "youtu.be", "tiktok.com", "instagram.com", "x.com", "twitter.com"}
BLOCKED_URL_PATTERNS = ("/player/", "/players/", "/player-profile", "/oyuncu-detay", "/squad/", "/stats/", "/games/", "/quizzes/", "/quiz/", "/live/", "/watch/", "/video/", "/betting/", "/odds/")
BLOCKED_WORDS = {"canlı izle", "canlı yayın", "watch live", "live stream", "iddia", "iddaa", "bahis", "betting", "odds", "casino", "basketball", "basketbol", "nba", "tennis", "formula 1", "ufc"}
FOREIGN_WORDS_RE = re.compile(r"\b(the|and|with|from|after|into|over|live|report|update|los|las|del|con|por|para|dos|das|nos|nas|com|der|die|das|und|für|fur|mit|von|nach|les|des|du|au|aux|pour|avec)\b", re.I)
TURKISH_MARKERS_RE = re.compile(r"\b(ve|ile|için|bir|bu|da|de|olarak|sonra|önce|karşı|maç|gol|transfer|sözleşme|kadro|sezon|şampiyonlar|ligi|açıkladı|duyurdu)\b", re.I)

_CACHE = {}

def clean_html(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", unescape(text or ""))).strip()

def is_blocked_item(text: str, source: str = "", url: str = "") -> bool:
    low, low_url = (text or "").lower(), (url or "").lower()
    return any(d in low_url for d in BLOCKED_DOMAINS) or any(p in low_url for p in BLOCKED_URL_PATTERNS) or any(w in low for w in BLOCKED_WORDS)

def split_title_and_outlet(title: str) -> tuple[str, str]:
    cleaned = clean_html(title)
    m = re.match(r"^(.*?)\s+(?:[-–—]|\|)\s+([^–—|\-]{2,40})$", cleaned)
    return (m.group(1).strip(), m.group(2).strip()) if m and len(m.group(2).split()) <= 4 else (cleaned, "")

def polish_tr(text: str) -> str:
    for pat, rep in [(r"\bManchester Utd\b", "Manchester United"), (r"\bSpurs\b", "Tottenham"), (r"\bArda Guler\b", "Arda Güler"), (r"\bKenan Yildiz\b", "Kenan Yıldız"), (r"\bHakan Calhanoglu\b", "Hakan Çalhanoğlu")]:
        text = re.sub(pat, rep, text, flags=re.I)
    return re.sub(r"\s+", " ", text).strip()

def needs_translation(text: str) -> bool:
    t = (text or "").strip()
    if len(t) < 4 or TURKISH_MARKERS_RE.search(t):
        return False
    return bool(FOREIGN_WORDS_RE.search(t) or (not re.search(r"[ğüşıöçĞÜŞİÖÇ]", t) and re.search(r"[a-zA-Z]{5,}", t)))

def _gtx_tr(text: str) -> str:
    url = f"https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl=tr&dt=t&q={urllib.parse.quote(text[:800])}"
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=6) as r:
        data = json.loads(r.read().decode("utf-8"))
    return "".join(p[0] for p in data[0] if p and p[0]).strip() if isinstance(data, list) and data and isinstance(data[0], list) else ""

def translate_strict(text: str) -> str | None:
    text = (text or "").strip()
    if not text or text in _CACHE:
        return _CACHE.get(text)
    if not needs_translation(text):
        _CACHE[text] = polish_tr(text)
        return _CACHE[text]
    for fn in (_gtx_tr, lambda t: GoogleTranslator(source="auto", target="tr").translate(t[:900]) if HAS_DEEP_TRANSLATOR else "", lambda t: MyMemoryTranslator(source="autodetect", target="tr-TR").translate(t[:450]) if HAS_DEEP_TRANSLATOR else ""):
        try:
            out = (fn(text) or "").strip()
            if out and out.lower() != text.lower():
                time.sleep(0.06)
                _CACHE[text] = polish_tr(out)
                return _CACHE[text]
        except Exception:
            continue
    _CACHE[text] = None
    return None

def extract_rss_image(node: ET.Element, raw_html: str = "") -> str:
    for el in node.iter():
        if el.tag.lower().endswith(("thumbnail", "content", "enclosure")):
            u = (el.attrib.get("url") or "").strip()
            if u.startswith("http"):
                return u
    m = re.search(r'<img[^>]+src=["\'](https?://[^"\']+)["\']', raw_html or "", flags=re.I)
    return m.group(1).strip() if m else ""

def _norm(s: str) -> str:
    return (s or "").translate(str.maketrans("ğüşıöçĞÜŞİÖÇ", "gusiocGUSIOC")).lower()

def classify_category(title: str, summary: str, source: str) -> str:
    blob = _norm(f"{title} {summary}")
    if any(_norm(p) in blob for p in TURKISH_PLAYERS):
        return "Dış Basında Türkler"
    if any(_norm(c) in blob for c in TURKISH_CLUBS):
        return "Kulüplerimiz Avrupa'da"
    if any(k in blob for k in ("transfer", "contract", "loan", "deal", "fichajes", "mercado", "transfert")):
        return "Transfer Radarı"
    return "Dünya Futbol Gündemi"

def parse_date(raw: str) -> str:
    tz = timezone(timedelta(hours=3))
    for fn in (lambda s: parsedate_to_datetime(s), lambda s: datetime.fromisoformat(s.replace("Z", "+00:00"))):
        try:
            if raw:
                return fn(raw).astimezone(tz).strftime("%Y-%m-%d %H:%M")
        except Exception:
            pass
    return datetime.now(tz).strftime("%Y-%m-%d %H:%M")

def extract_entries(root: ET.Element):
    out = []
    for n in root.findall(".//item")[:15]:
        t, l, d, p = clean_html(n.findtext("title") or ""), (n.findtext("link") or "").strip(), clean_html(n.findtext("description") or ""), (n.findtext("pubDate") or "").strip()
        if t and l:
            out.append((t, l, d, p, extract_rss_image(n, d)))
    if out:
        return out
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    for n in root.findall(".//atom:entry", ns)[:15]:
        t = clean_html(n.findtext("atom:title", default="", namespaces=ns))
        s = clean_html(n.findtext("atom:content", default="", namespaces=ns) or n.findtext("atom:summary", default="", namespaces=ns))
        p = (n.findtext("atom:updated", default="", namespaces=ns) or n.findtext("atom:published", default="", namespaces=ns)).strip()
        el = n.find("atom:link[@href]", ns)
        l = (el.attrib.get("href") or "").strip() if el is not None else ""
        if t and l:
            out.append((t, l, s, p, extract_rss_image(n, s)))
    return out

def fetch_feed(source: str, url: str) -> list[dict]:
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=12) as r:
        root = ET.fromstring(r.read())
    items = []
    for t_raw, link, desc_raw, pub_raw, img in extract_entries(root):
        if is_blocked_item(f"{t_raw} {desc_raw} {link}", source, link):
            continue
        core_t, outlet = split_title_and_outlet(t_raw)
        title_tr = translate_strict(core_t) or polish_tr(core_t)
        outlet_tr = polish_tr(outlet) if outlet else source
        cat = classify_category(f"{t_raw} {title_tr}", desc_raw, source)
        b1 = translate_strict(desc_raw[:260]) or f"{outlet_tr} haberinde öne çıkan başlık: {title_tr}."
        items.append({
            "id": hashlib.sha256(link.encode("utf-8")).hexdigest()[:16],
            "title": title_tr, "outlet": outlet_tr, "category": cat, "source": source, "tone": "Nötr",
            "published_at": parse_date(pub_raw), "image": img,
            "bullets": [b1, f"{cat} başlığı altında gelişmeler izleniyor."],
            "context": f"{outlet_tr} üzerinden derlenen dış basın özeti.", "url": link,
        })
    return items

def main():
    existing = []
    if os.path.exists(DATA_PATH):
        try:
            loaded = json.load(open(DATA_PATH, encoding="utf-8"))
            if isinstance(loaded, list):
                existing = [x for x in loaded if isinstance(x, dict) and x.get("source") != "SporGündem / Test"]
        except Exception:
            existing = []
    seen_ids = {x.get("id") for x in existing if x.get("id")}
    fresh = []
    for src, url in RSS_FEEDS:
        try:
            for e in fetch_feed(src, url):
                if e["id"] not in seen_ids:
                    seen_ids.add(e["id"])
                    fresh.append(e)
        except Exception as exc:
            print(f"Feed error ({src}): {exc}")
    merged = sorted(fresh + existing, key=lambda x: x.get("published_at") or "", reverse=True)[:MAX_ITEMS]
    os.makedirs(os.path.dirname(DATA_PATH), exist_ok=True)
    json.dump(merged, open(DATA_PATH, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(f"Added {len(fresh)} new items. Total: {len(merged)}.")

if __name__ == "__main__":
    main()
