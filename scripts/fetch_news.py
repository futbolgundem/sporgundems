import hashlib
import json
import os
import re
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
from html import unescape

RSS_FEEDS = [
    ("BBC Sport / İngiltere", "https://feeds.bbci.co.uk/sport/football/rss.xml"),
    ("Sky Sports / İngiltere", "https://www.skysports.com/rss/11095"),
]

DATA_PATH = "data/news.json"
MAX_ITEMS = 60


def clean_html(text: str) -> str:
    text = unescape(text or "")
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def classify_category(title: str, summary: str) -> str:
    blob = f"{title} {summary}".lower()
    if any(k in blob for k in ["arda guler", "arda güler", "kenan yildiz", "kenan yıldız", "calhanoglu", "çalhanoğlu", "kadioglu", "kadıoğlu", "kokcu", "kökçü", "turkish", "türkiye"]):
        return "Dış Basında Türkler"
    if any(k in blob for k in ["galatasaray", "fenerbahce", "fenerbahçe", "besiktas", "beşiktaş", "trabzonspor", "super lig", "süper lig"]):
        return "Kulüplerimiz Avrupa'da"
    if any(k in blob for k in ["transfer", "contract", "loan", "bid", "deal", "signed", "move to", "fee"]):
        return "Transfer Radarı"
    return "Avrupa Futbol Gündemi"


def classify_tone(title: str, summary: str) -> str:
    blob = f"{title} {summary}".lower()
    if any(k in blob for k in ["ban", "sack", "fired", "crisis", "injury", "defeat", "slammed", "critic", "concern", "charged"]):
        return "Eleştirel"
    if any(k in blob for k in ["win", "wins", "extend", "deal", "praise", "boost", "record", "title", "qualified"]):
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
    return datetime.now(tr_tz).strftime("%Y-%m-%d %H:%M")


def fetch_feed(source: str, url: str) -> list[dict]:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 SporGundemBot/1.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        xml_bytes = resp.read()

    root = ET.fromstring(xml_bytes)
    items = []
    for node in root.findall(".//item")[:15]:
        title = clean_html(node.findtext("title") or "")
        link = (node.findtext("link") or "").strip()
        desc = clean_html(node.findtext("description") or "")
        pub = parse_date(node.findtext("pubDate") or "")
        if not title or not link:
            continue

        summary = desc if desc else title
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", summary) if s.strip()]
        bullets = sentences[:3] if sentences else [title]
        while len(bullets) < 3:
            bullets.append(f"{source} üzerinden aktarılan gelişme takip ediliyor.")

        items.append({
            "id": hashlib.sha256(link.encode("utf-8")).hexdigest()[:16],
            "title": title,
            "category": classify_category(title, summary),
            "source": source,
            "tone": classify_tone(title, summary),
            "published_at": pub,
            "bullets": bullets[:3],
            "context": "Otomatik RSS akışıyla çekildi. Detay ve doğrulama için kaynak bağlantısını kontrol edin.",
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

    seen_ids = set()
    seen_urls = set()
    for item in existing:
        if item.get("id"):
            seen_ids.add(item["id"])
        if item.get("url"):
            seen_urls.add(item["url"])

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
