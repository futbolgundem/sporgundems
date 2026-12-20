import hashlib
import json
import os
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
from html import unescape

RSS_FEEDS = [
    ("BBC Sport / İngiltere", "https://feeds.bbci.co.uk/sport/football/rss.xml"),
    ("Sky Sports / İngiltere", "https://www.skysports.com/rss/11095"),
    ("Google Alerts / Türkler", "https://www.google.com/alerts/feeds/11259917412564878129/9505686691127749670"),
]

DATA_PATH = "data/news.json"
MAX_ITEMS = 60


def clean_html(text: str) -> str:
    text = unescape(text or "")
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def translate_to_tr(text: str) -> str:
    text = (text or "").strip()
    if not text:
        return text
    try:
        q = urllib.parse.quote(text[:1000])
        url = f"https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl=tr&dt=t&q={q}"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        translated = "".join(part[0] for part in data[0] if part and part[0]).strip()
        return translated or text
    except Exception:
        return text


def classify_category(title: str, summary: str) -> str:
    blob = f"{title} {summary}".lower()
    if any(k in blob for k in [
        "arda guler", "arda güler", "kenan yildiz", "kenan yıldız",
        "calhanoglu", "çalhanoğlu", "kadioglu", "kadıoğlu", "kokcu", "kökçü",
        "zeki celik", "zeki çelik", "ozan kabak", "merih demiral",
        "kerem akturkoglu", "kerem aktürkoğlu", "baris alper", "barış alper",
        "yunus akgun", "yunus akgün", "can uzun", "atakan karazor",
        "eren dinkci", "eren dinkçi", "emirhan ilkhan", "enes unal", "enes ünal",
        "altay bayindir", "altay bayındır", "berke ozer", "berke özer",
        "turkish", "türkiye"
    ]):
        return "Dış Basında Türkler"
    if any(k in blob for k in ["galatasaray", "fenerbahce", "fenerbahçe", "besiktas", "beşiktaş", "trabzonspor", "super lig", "süper lig"]):
        return "Kulüplerimiz Avrupa'da"
    if any(k in blob for k in ["transfer", "contract", "loan", "bid", "deal", "signed", "move to", "fee", "january signings"]):
        return "Transfer Radarı"
    return "Avrupa Futbol Gündemi"


def classify_tone(title: str, summary: str) -> str:
    blob = f"{title} {summary}".lower()
    if any(k in blob for k in ["ban", "sack", "fired", "crisis", "injury", "defeat", "slammed", "critic", "concern", "charged", "relegation", "slips up"]):
        return "Eleştirel"
    if any(k in blob for k in ["win", "wins", "extend", "deal", "praise", "boost", "record", "title", "qualified", "thriving"]):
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


def build_bullets(summary: str, title: str) -> list[str]:
    base = summary if summary and summary.lower() != title.lower() else title
    parts = [p.strip(" -•") for p in re.split(r"(?<=[.!?])\s+|\s+-\s+", base) if p.strip()]
    bullets = []
    for p in parts:
        tr_p = translate_to_tr(p)
        if tr_p and tr_p not in bullets:
            bullets.append(tr_p)
        if len(bullets) == 3:
            break
    if not bullets:
        bullets = [translate_to_tr(title)]
    return bullets


def extract_entries(root: ET.Element) -> list[tuple[str, str, str, str]]:
    entries = []

    for node in root.findall(".//item")[:15]:
        title = clean_html(node.findtext("title") or "")
        link = (node.findtext("link") or "").strip()
        desc = clean_html(node.findtext("description") or "")
        pub = (node.findtext("pubDate") or "").strip()
        if title and link:
            entries.append((title, link, desc, pub))

    if entries:
        return entries

    ns = {"atom": "http://www.w3.org/2005/Atom"}
    for node in root.findall(".//atom:entry", ns)[:15]:
        title = clean_html(node.findtext("atom:title", default="", namespaces=ns))
        summary = clean_html(
            node.findtext("atom:content", default="", namespaces=ns)
            or node.findtext("atom:summary", default="", namespaces=ns)
        )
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
        if title and link:
            entries.append((title, link, summary, pub))

    return entries


def fetch_feed(source: str, url: str) -> list[dict]:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 SporGundemBot/1.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        xml_bytes = resp.read()

    root = ET.fromstring(xml_bytes)
    items = []
    for title_raw, link, desc_raw, pub_raw in extract_entries(root):
        pub = parse_date(pub_raw)
        title_tr = translate_to_tr(title_raw)
        bullets = build_bullets(desc_raw, title_raw)
        cat = classify_category(f"{title_raw} {title_tr}", desc_raw)
        tone = classify_tone(f"{title_raw} {title_tr}", desc_raw)

        items.append({
            "id": hashlib.sha256(link.encode("utf-8")).hexdigest()[:16],
            "title": title_tr,
            "category": cat,
            "source": source,
            "tone": tone,
            "published_at": pub,
            "bullets": bullets,
            "context": "Yabancı basın özetidir; ayrıntılar için kaynak bağlantısına bakın.",
            "url": link,
        })
    return items


def main() -> None:
    existing = []
    if os.path.exists(DATA_PATH):
        with open(DATA_PATH, "r", encoding="utf-8") as f:
            try:
                loaded = json.load(f)
                if isinstance(loaded, list):
                    existing = loaded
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

    merged = (fresh + existing)[:MAX_ITEMS]
    os.makedirs(os.path.dirname(DATA_PATH), exist_ok=True)
    with open(DATA_PATH, "w", encoding="utf-8") as f:
        json.dump(merged, f, ensure_ascii=False, indent=2)
    print(f"Added {len(fresh)} new items. Total: {len(merged)}")


if __name__ == "__main__":
    main()
