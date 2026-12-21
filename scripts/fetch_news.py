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

RSS_FEEDS = [
    ("Google Alerts / Türkler", "https://www.google.com/alerts/feeds/11259917412564878129/9505686691127749670"),
    (
        "Google News / Türkler",
        "https://news.google.com/rss/search?q=(%22Arda+Guler%22+OR+%22Kenan+Yildiz%22+OR+%22Hakan+Calhanoglu%22+OR+%22Ferdi+Kadioglu%22+OR+%22Orkun+Kokcu%22+OR+%22Zeki+Celik%22+OR+%22Can+Uzun%22+OR+%22Enes+Unal%22)+football+-basketball+-basketbol+-NBA+-EuroLeague+-quiz+-game+-betting+-odds+-stream+-highlights&hl=en-US&gl=US&ceid=US:en",
    ),
    (
        "Google News / Kulüpler Avrupa",
        "https://news.google.com/rss/search?q=(Galatasaray+OR+Fenerbahce+OR+Besiktas+OR+Trabzonspor)+AND+(Champions+League+OR+Europa+League+OR+Conference+League+OR+UEFA+OR+Europe)+football+-basketball+-basketbol+-NBA+-EuroLeague+-betting+-odds+-stream&hl=en-US&gl=US&ceid=US:en",
    ),
    ("BBC Sport / İngiltere", "https://feeds.bbci.co.uk/sport/football/rss.xml"),
    ("Sky Sports / İngiltere", "https://www.skysports.com/rss/11095"),
]

DATA_PATH = "data/news.json"
MAX_ITEMS = 45

BLOCKED_DOMAINS = {
    "tff.org",
    "footballparadise.com",
    "talkbasket.net",
    "youtube.com",
    "youtu.be",
    "tiktok.com",
    "instagram.com",
    "x.com",
    "twitter.com",
}

BLOCKED_URL_PATTERNS = (
    "/player/",
    "/players/",
    "/player-profile",
    "/oyuncu-detay",
    "/squad/",
    "/stats/",
    "/statistics/",
    "/games/",
    "/quizzes/",
    "/quiz/",
    "who-am-i",
    "/live/",
    "/live-scores",
    "/watch/",
    "/video/",
    "/highlights/",
    "/betting/",
    "/odds/",
)

BLOCKED_WORDS = {
    "player profile", "market value", "date of birth", "preferred foot",
    "contract expires", "appearances", "goals and assists", "career stats",
    "oyuncu detayları tff", "türkiye futbol federasyonu resmi sitesi",
    "hüdayi enes erkek", "esenler erokspor", "bandırmaspor", "1. lig", "2. lig", "3. lig",
    "spor sporları", "yuvarlak masa.io",
    "canlı!", "canlı izle", "canlı yayın", "canlı anlatım", "canlı skor", "canlı maç",
    "maç takibi", "dakika dakika", "gol izle", "gol videosu", "golleri izle",
    "özet izle", "maç özeti", "video izle", "watch live", "live stream", "free stream",
    "how to watch", "watch online", "highlights", "goal video", "watch goals",
    "live blog", "live tracker", "match tracker", "score tracker",
    "iddia", "iddaa", "bahis", "oran", "oranlar", "kupon", "banko", "üst vs alt",
    "alt/üst", "alt üst", "over/under", "betting", "odds", "bookmaker", "sportsbook",
    "tipster", "accumulator", "acca", "parlay", "wager", "casino", "promo code",
    "ben kimim", "who am i", "quiz", "testleri", "zeka oyunları", "beşte beş",
    "bulmaca", "crossword", "trivia", "predictor", "fantasy",
    "basketball", "basketbol", "nba", "euroleague", "eurocup", "fiba", "bsl",
    "reggie perry", "volleyball", "voleybol", "handball", "hentbol",
    "tennis", "tenis", "formula 1", "motogp", "ufc", "boxing", "boks", "esports",
    "kaza", "motokurye", "tahliye", "duruşma", "mahkeme", "savcı", "tutuklandı",
    "cinayet", "yaralandı", "ölü", "kırmızı ışık", "trafik", "deprem", "yangın",
    "seçim", "meclis", "bakan", "erdoğan", "imamoğlu", "özel",
    "beğeni", "görüntüleme", "abone", "affiliate", "komisyon", "ortaklık", "mashable",
}

FOOTBALL_SIGNALS = {
    "football", "soccer", "futbol", "goal", "gol", "transfer", "uefa", "fifa",
    "champions league", "europa league", "conference league", "premier league",
    "la liga", "serie a", "bundesliga", "ligue 1", "süper lig", "super lig",
    "arda güler", "arda guler", "kenan yıldız", "kenan yildiz", "hakan çalhanoğlu",
    "ferdi kadıoğlu", "orkun kökçü", "zeki çelik", "can uzun", "enes ünal",
    "kerem aktürkoğlu", "barış alper", "yunus akgün", "galatasaray", "fenerbahçe",
    "beşiktaş", "trabzonspor", "real madrid", "barcelona", "juventus", "inter",
    "arsenal", "liverpool", "manchester", "milan", "bayern", "maç", "teknik direktör",
}

_TRANSLATE_CACHE = {}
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
    if "@" in low and ("beğeni" in low or "görüntüleme" in low or "dakika önce" in low):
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
    return cleaned, ""


def polish_tr(text: str) -> str:
    replacements = [
        (r"\bManchester Utd\b", "Manchester United"),
        (r"\bSpurs\b", "Tottenham"),
        (r"\bLa Liga\b", "LaLiga"),
        (r"\bChampions League\b", "Şampiyonlar Ligi"),
        (r"\bEuropa League\b", "Avrupa Ligi"),
        (r"\bConference League\b", "Konferans Ligi"),
        (r"\btransfer penceresi\b", "transfer dönemi"),
        (r"\bTürkler\b", "Türk futbolcular"),
    ]
    out = text
    for pattern, repl in replacements:
        out = re.sub(pattern, repl, out, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", out).strip()


def looks_english(text: str) -> bool:
    low = (text or "").lower()
    if not low:
        return False
    if re.search(r"[ğüşıöçĞÜŞİÖÇ]", text):
        return False
    hits = re.findall(
        r"\b(the|and|with|from|after|into|over|thrash|win|wins|draw|fc|united|city|to|for|in|on|of|at|as|by|his|her|their|late|point|lead|ahead)\b",
        low,
    )
    return len(hits) >= 2


def _google_gtx_tr(text: str, timeout: int = 8) -> str:
    q = urllib.parse.quote(text[:800])
    url = f"https://translate.googleapis.com/translate_a/single?client=gtx&sl=en&tl=tr&dt=t&q={q}"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "application/json,text/plain,*/*",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if isinstance(data, list) and data and isinstance(data[0], list):
        return "".join(part[0] for part in data[0] if part and part[0]).strip()
    return ""


def _mymemory_tr(text: str, timeout: int = 8) -> str:
    q = urllib.parse.quote(text[:400])
    url = f"https://api.mymemory.translated.net/get?q={q}&langpair=en|tr"
    req = urllib.request.Request(url, headers={"User-Agent": "SporGundemBot/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    out = ((data.get("responseData") or {}).get("translatedText") or "").strip()
    if out and "MYMEMORY WARNING" not in out.upper():
        return out
    return ""


def translate_to_tr(text: str) -> str:
    global _TRANSLATE_FAILS
    text = (text or "").strip()
    if not text:
        return text
    if text in _TRANSLATE_CACHE:
        return _TRANSLATE_CACHE[text]
    if not looks_english(text):
        res = polish_tr(text)
        _TRANSLATE_CACHE[text] = res
        return res

    try:
        translated = _google_gtx_tr(text, timeout=8)
        if translated and translated.lower() != text.lower():
            time.sleep(0.2)
            res = polish_tr(translated)
            _TRANSLATE_CACHE[text] = res
            return res
    except Exception as exc:
        _TRANSLATE_FAILS += 1
        if _TRANSLATE_FAILS <= 5:
            print(f"Translate GTX error: {exc}")

    try:
        fallback = _mymemory_tr(text, timeout=8)
        if fallback and fallback.lower() != text.lower():
            res = polish_tr(fallback)
            _TRANSLATE_CACHE[text] = res
            return res
    except Exception as exc:
        _TRANSLATE_FAILS += 1
        if _TRANSLATE_FAILS <= 5:
            print(f"Translate MyMemory error: {exc}")

    res = polish_tr(text)
    _TRANSLATE_CACHE[text] = res
    return res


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
        with urllib.request.urlopen(req, timeout=3) as resp:
            html = resp.read(32768).decode("utf-8", errors="ignore")
        m = re.search(
            r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\'](https?://[^"\']+)["\']',
            html,
            flags=re.IGNORECASE,
        )
        return m.group(1).strip() if m else ""
    except Exception:
        return ""


def classify_category(title: str, summary: str, source: str) -> str:
    if "Kulüpler" in source:
        return "Kulüplerimiz Avrupa'da"
    if "Türkler" in source:
        return "Dış Basında Türkler"
    blob = f"{title} {summary}".lower()
    if any(k in blob for k in [
        "arda guler", "arda güler", "kenan yildiz", "kenan yıldız",
        "calhanoglu", "çalhanoğlu", "kadioglu", "kadıoğlu", "kokcu", "kökçü",
        "zeki celik", "zeki çelik", "ozan kabak", "merih demiral",
        "kerem akturkoglu", "kerem aktürkoğlu", "baris alper", "barış alper",
        "yunus akgun", "yunus akgün", "can uzun", "atakan karazor",
        "eren dinkci", "eren dinkçi", "emirhan ilkhan", "enes unal", "enes ünal",
        "altay bayindir", "altay bayındır", "berke ozer", "berke özer",
    ]):
        return "Dış Basında Türkler"
    if any(k in blob for k in ["galatasaray", "fenerbahce", "fenerbahçe", "besiktas", "beşiktaş", "trabzonspor", "süper lig", "super lig"]):
        return "Kulüplerimiz Avrupa'da"
    if any(k in blob for k in ["transfer", "sözleşme", "kiralık", "bonservis", "imza", "contract", "loan", "bid", "deal", "signed"]):
        return "Transfer Radarı"
    return "Avrupa Futbol Gündemi"


def classify_tone(title: str, summary: str) -> str:
    blob = f"{title} {summary}".lower()
    if any(k in blob for k in ["ceza", "kovuldu", "kriz", "sakat", "yenilgi", "eleştiri", "ban", "sack", "crisis", "injury", "defeat", "slammed", "relegation"]):
        return "Eleştirel"
    if any(k in blob for k in ["galibiyet", "anlaşma", "övgü", "rekor", "şampiyon", "win", "wins", "extend", "deal", "praise", "record", "title", "thriving"]):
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
        tr_p = translate_to_tr(p)
        if tr_p and tr_p.lower() != title_tr.lower() and tr_p not in bullets:
            bullets.append(tr_p)
        if len(bullets) == 3:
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
    for node in root.findall(".//item")[:12]:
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
    for node in root.findall(".//atom:entry", ns)[:12]:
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


def fetch_feed(source: str, url: str) -> list[dict]:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 SporGundemBot/1.0"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        xml_bytes = resp.read()

    root = ET.fromstring(xml_bytes)
    items = []
    for title_raw, link, desc_raw, pub_raw, rss_img in extract_entries(root):
        if is_blocked_item(f"{title_raw} {desc_raw} {link}", source, link):
            continue
        pub = parse_date(pub_raw)
        core_title, outlet = split_title_and_outlet(title_raw)
        title_tr = translate_to_tr(core_title)
        outlet_tr = translate_to_tr(outlet) if outlet else source
        cat = classify_category(f"{title_raw} {title_tr}", desc_raw, source)
        bullets = build_bullets(desc_raw, title_tr, outlet_tr, cat)
        tone = classify_tone(f"{title_raw} {title_tr}", desc_raw)
        image = rss_img or fetch_og_image(link)

        items.append({
            "id": hashlib.sha256(link.encode("utf-8")).hexdigest()[:16],
            "title": title_tr,
            "outlet": outlet_tr,
            "category": cat,
            "source": source,
            "tone": tone,
            "published_at": pub,
            "image": image,
            "bullets": bullets,
            "context": f"{outlet_tr} üzerinden derlenen dış basın özeti; tam metin için kaynak bağlantısına geçin.",
            "url": link,
        })
    return items


def sanitize_existing(loaded: list) -> list[dict]:
    cleaned = []
    translated_count = 0
    for x in loaded:
        if not isinstance(x, dict) or x.get("source") == "SporGündem / Test":
            continue
        url = x.get("url", "")
        source = x.get("source", "")
        blob = f"{url} {x.get('title','')} {x.get('outlet','')} {x.get('context','')} {' '.join(x.get('bullets') or [])}"
        if is_blocked_item(blob, source, url):
            continue
        if translated_count < 20:
            old_t = x.get("title", "")
            new_t = translate_to_tr(old_t)
            if new_t != old_t:
                x["title"] = new_t
                translated_count += 1
            old_bullets = x.get("bullets") or []
            new_bullets = [translate_to_tr(b) for b in old_bullets if b]
            if new_bullets:
                x["bullets"] = new_bullets
        cleaned.append(x)
    return cleaned


def main() -> None:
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

    fresh = []
    for source, url in RSS_FEEDS:
        try:
            for entry in fetch_feed(source, url):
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
    print(f"Added {len(fresh)} new items. Total: {len(merged)}. Translate fails: {_TRANSLATE_FAILS}")


if __name__ == "__main__":
    main()
