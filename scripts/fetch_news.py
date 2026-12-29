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
    ("Google News / Kenan", "Dış Basında Türkler", "https://news.google.com/rss/search?q=Kenan+Yildiz+football&hl=en-US&gl=US&ceid=US:en", "en"),
    ("Google News / Arda", "Dış Basında Türkler", "https://news.google.com/rss/search?q=Arda+Guler+football&hl=en-US&gl=US&ceid=US:en", "en"),
    ("Google News / Kulüpler", "Kulüplerimiz Avrupa'da", "https://news.google.com/rss/search?q=(Galatasaray+OR+Fenerbahce+OR+Besiktas+OR+Trabzonspor)+transfer&hl=en-US&gl=US&ceid=US:en", "en"),
    ("Google News / Transfer", "Transfer Radarı", "https://news.google.com/rss/search?q=football+transfer+rumours&hl=en-US&gl=US&ceid=US:en", "en"),
]

# Repoda bu dosyalar varsa birebir çalışır; yoksa aşağıda SVG data URI fallback kullanılır.
REPO_FALLBACKS = {
    "Dış Basında Türkler": "assets/og-turkler.jpg",
    "Kulüplerimiz Avrupa'da": "assets/og-avrupa.jpg",
    "Transfer Radarı": "assets/og-transfer.jpg",
    "Dünya Futbol Gündemi": "assets/og-dunya.jpg",
}

_CACHE = {}
_OG_CACHE = {}
_GT_FAILS = 0
_MM_FAILS = 0

BAD_MARKERS = (
    "INVALID SOURCE LANGUAGE",
    "MYMEMORY WARNING",
    "LANGPAIR=",
    "RFC3066",
)


def make_svg_fallback(category: str, outlet: str) -> str:
    label = html.escape((category or "Spor Gündemi")[:36])
    sub = html.escape((outlet or "SporGündem")[:32])
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="630" viewBox="0 0 1200 630">'
        '<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0%" stop-color="#1b1424"/><stop offset="100%" stop-color="#3b1d36"/>'
        '</linearGradient></defs>'
        '<rect width="1200" height="630" fill="url(#g)"/>'
        '<circle cx="980" cy="315" r="190" fill="none" stroke="#ffffff" stroke-opacity="0.12" stroke-width="24"/>'
        f'<text x="72" y="120" fill="#e5b8c8" font-family="Arial,sans-serif" font-size="30" font-weight="700">{label}</text>'
        '<text x="72" y="340" fill="#ffffff" font-family="Arial,sans-serif" font-size="72" font-weight="800">SPORGÜNDEM</text>'
        f'<text x="72" y="405" fill="#d0c6d4" font-family="Arial,sans-serif" font-size="32">{sub}</text>'
        '</svg>'
    )
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")


def fallback_image(category: str, outlet: str) -> str:
    rel = REPO_FALLBACKS.get(category)
    if rel and Path(rel).exists():
        return rel
    return make_svg_fallback(category, outlet)


def is_error_text(val: str) -> bool:
    u = (val or "").upper()
    return any(m in u for m in BAD_MARKERS)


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
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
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
        href = enc.get("href") or enc.get("url") or ""
        if href and ("image" in str(enc.get("type", "")).lower() or re.search(r"\.(jpg|jpeg|png|webp)(\?|$)", href, re.I)):
            return href
    for m in entry.get("media_content") or []:
        if m.get("url"):
            return m["url"]
    for t in entry.get("media_thumbnail") or []:
        if t.get("url"):
            return t["url"]
    for l in entry.get("links") or []:
        href = l.get("href") or ""
        if href and (str(l.get("type", "")).startswith("image/") or l.get("rel") == "enclosure"):
            return href
    for field in ("summary", "description"):
        html_val = entry.get(field) or ""
        m = re.search(r'<img[^>]+src=["\']([^"\']+)["\']', html_val, re.I)
        if m:
            return html.unescape(m.group(1))
    return ""


def decode_google_news_url(url: str) -> str:
    m = re.search(r"/articles/([A-Za-z0-9_-]+)", url)
    if not m:
        return url
    token = m.group(1)
    pad = "=" * (-len(token) % 4)
    try:
        raw = base64.urlsafe_b64decode(token + pad)
        found = re.findall(rb"https?://[A-Za-z0-9./_%?=&-]+", raw)
        for cand in found:
            s = cand.decode("utf-8", errors="ignore")
            if "news.google.com" not in s and "google.com" not in s:
                return s
    except Exception:
        pass
    return url


def fetch_og_image(url: str) -> str:
    if not url or not url.startswith(("http://", "https://")):
        return ""
    target = decode_google_news_url(url) if "news.google.com" in url else url
    if target in _OG_CACHE:
        return _OG_CACHE[target]
    try:
        req = urllib.request.Request(
            target,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Accept": "text/html,application/xhtml+xml",
            },
        )
        with urllib.request.urlopen(req, timeout=3) as r:
            final_url = r.geturl() or target
            body = r.read(120_000).decode("utf-8", errors="ignore")
        patterns = [
            r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']',
            r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image["\']',
            r'<meta[^>]+name=["\']twitter:image(?::src)?["\'][^>]+content=["\']([^"\']+)["\']',
        ]
        for pat in patterns:
            m = re.search(pat, body, re.I)
            if m:
                img = html.unescape(m.group(1)).strip()
                if img.startswith("//"):
                    img = "https:" + img
                elif img.startswith("/"):
                    img = urllib.parse.urljoin(final_url, img)
                if img.startswith(("http://", "https://")):
                    _OG_CACHE[target] = img
                    return img
    except Exception:
        pass
    _OG_CACHE[target] = ""
    return ""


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

    existing_sorted = sorted(
        [x for x in existing_raw if isinstance(x, dict) and x.get("url")],
        key=lambda x: str(x.get("published_at") or ""),
        reverse=True,
    )

    by_url = {}
    purged = 0
    retranslated = 0
    images_filled = 0

    for item in existing_sorted:
        title = clean_text(item.get("title") or "")
        bullets = [clean_text(str(b)) for b in (item.get("bullets") or [])]
        if is_error_text(title) or any(is_error_text(b) for b in bullets):
            purged += 1
            continue

        if not looks_turkish(title) and retranslated < 60:
            outlet_name = str(item.get("outlet") or "").lower()
            src_lang = "it" if "gazzetta" in outlet_name else "en"
            tr_title = tr_translate(title, src_lang)
            if tr_title and not is_error_text(tr_title) and tr_title != title:
                item["title"] = tr_title
                if bullets:
                    tr_b0 = tr_translate(bullets[0], src_lang)
                    if tr_b0 and not is_error_text(tr_b0):
                        bullets[0] = tr_b0
                    item["bullets"] = bullets
                retranslated += 1

        img = (item.get("image") or "").strip()
        cat = item.get("category") or "Dünya Futbol Gündemi"
        outlet = item.get("outlet") or "SporGündem"
        if (not img or img.startswith("data:image/svg+xml")) and images_filled < 30:
            og = fetch_og_image(item["url"])
            if og:
                item["image"] = og
                images_filled += 1
            elif not img:
                item["image"] = fallback_image(cat, outlet)
        elif not img:
            item["image"] = fallback_image(cat, outlet)

        by_url[item["url"]] = item

    added = 0
    fetched_ok = 0

    for outlet, category, url, src_lang in FEEDS:
        try:
            parsed = feedparser.parse(url)
            entries = parsed.entries or []
            if entries:
                fetched_ok += 1
            for entry in entries[:4]:
                link = (entry.get("link") or "").strip()
                raw_title = clean_text(entry.get("title") or "")
                if not link or not raw_title or is_error_text(raw_title) or link in by_url:
                    continue
                image = extract_image(entry)
                if not image and images_filled < 30:
                    image = fetch_og_image(link)
                    if image:
                        images_filled += 1
                if not image:
                    src_url = (entry.get("source") or {}).get("url") or ""
                    if src_url and images_filled < 30:
                        image = fetch_og_image(src_url)
                        if image:
                            images_filled += 1
                if not image:
                    image = fallback_image(category, outlet)

                title_tr = tr_translate(raw_title, src_lang) or raw_title
                summary_raw = clean_text(entry.get("summary") or "")
                summary_tr = (tr_translate(summary_raw[:220], src_lang) or summary_raw[:220]) if summary_raw else title_tr
                item_id = hashlib.md5(link.encode("utf-8")).hexdigest()[:16]
                by_url[link] = {
                    "id": item_id,
                    "title": title_tr,
                    "outlet": outlet,
                    "category": category,
                    "source": outlet,
                    "tone": "Nötr",
                    "published_at": parse_pub_date(entry),
                    "image": image,
                    "bullets": [
                        summary_tr,
                        f"{category} başlığı altında gelişmeler izleniyor.",
                    ],
                    "context": f"{outlet} üzerinden derlenen dış basın özeti.",
                    "url": link,
                    "sources": [outlet],
                }
                added += 1
        except Exception as exc:
            print(f"[WARN] {outlet}: {exc}")

    items = list(by_url.values())
    items.sort(key=lambda x: str(x.get("published_at") or ""), reverse=True)
    items = items[:120]

    payload = (
        {
            "updated_at": NOW_STR,
            "timezone": "Europe/Istanbul (+03:00)",
            "items": items,
        }
        if is_dict_format
        else items
    )

    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"[DONE] feeds_ok={fetched_ok}/{len(FEEDS)} purged={purged} "
        f"retranslated={retranslated} images_filled={images_filled} added={added} "
        f"total={len(items)} gt_fails={_GT_FAILS} mm_fails={_MM_FAILS} now_tr={NOW_STR}"
    )


if __name__ == "__main__":
    main()
