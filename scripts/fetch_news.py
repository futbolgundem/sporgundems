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

ENTITY_MAP = [
    (r"\bkenan\s+y[iı]ld[iı]z\b|\byildiz\b", "Kenan Yıldız", "Kenan Yildiz"),
    (r"\barda\s+g[uü]ler\b|\bguler\b", "Arda Güler", "Arda Guler"),
    (r"\bhakan\s+[cç]alhano[gğ]lu\b", "Hakan Çalhanoğlu", "Hakan Calhanoglu"),
    (r"\borkun\s+k[oö]k[cç][uü]\b", "Orkun Kökçü", "Orkun Kokcu"),
    (r"\bkerem\s+akt[uü]rko[gğ]lu\b", "Kerem Aktürkoğlu", "Kerem Akturkoglu"),
    (r"\bferdi\s+kad[iı]o[gğ]lu\b", "Ferdi Kadıoğlu", "Ferdi Kadioglu"),
    (r"\bcristiano\s+ronaldo\b", "Cristiano Ronaldo", "Cristiano Ronaldo"),
    (r"\blionel\s+messi\b", "Lionel Messi", "Lionel Messi"),
    (r"\bkylian\s+mbapp[eé]\b", "Kylian Mbappé", "Kylian Mbappe"),
    (r"\breal\s+madrid\b", "Real Madrid CF", "Real Madrid"),
    (r"\bbarcelona\b", "FC Barcelona", "FC Barcelona"),
    (r"\bjuventus\b", "Juventus FC", "Juventus"),
    (r"\bac\s+milan\b|\bmilan\b", "AC Milan", "AC Milan"),
    (r"\binter\b", "Inter Milan", "Inter Milan"),
    (r"\barsenal\b", "Arsenal F.C.", "Arsenal"),
    (r"\bparis\s+saint-germain\b|\bpsg\b", "Paris Saint-Germain F.C.", "Paris Saint-Germain"),
    (r"\bgalatasaray\b", "Galatasaray S.K.", "Galatasaray"),
    (r"\bfenerbah[cç]e\b", "Fenerbahçe S.K.", "Fenerbahce"),
    (r"\bbe[sş]ikta[sş]\b", "Beşiktaş J.K.", "Besiktas"),
    (r"\btrabzonspor\b", "Trabzonspor", "Trabzonspor"),
]

_CACHE = {}
_POOL_CACHE = {}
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

    # 1. Wikimedia Commons arama havuzu (birden fazla farklı görsel)
    try:
        params = urllib.parse.urlencode({
            "action": "query",
            "generator": "search",
            "gsrnamespace": "6",
            "gsrsearch": f"{commons_query} football",
            "gsrlimit": "10",
            "prop": "imageinfo",
            "iiprop": "url|mime|width",
            "iiurlwidth": "960",
            "format": "json",
        })
        url = f"https://commons.wikimedia.org/w/api.php?{params}"
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=5) as r:
            data = json.loads(r.read().decode("utf-8", errors="ignore"))
        pages = (data.get("query") or {}).get("pages") or {}
        for page in pages.values():
            infos = page.get("imageinfo") or []
            if not infos:
                continue
            info = infos[0]
            mime = str(info.get("mime") or "").lower()
            if "svg" in mime or "tiff" in mime:
                continue
            width = int(info.get("width") or 0)
            if width and width < 400:
                continue
            img = (info.get("thumburl") or info.get("url") or "").strip()
            if img.startswith("http") and img not in pool:
                pool.append(img)
    except Exception:
        pass

    # 2. Yedek: Wikipedia özet görseli
    if wiki_title:
        for lang in ("en", "tr"):
            try:
                slug = urllib.parse.quote(wiki_title.replace(" ", "_"))
                url = f"https://{lang}.wikipedia.org/api/rest_v1/page/summary/{slug}"
                req = urllib.request.Request(url, headers=headers)
                with urllib.request.urlopen(req, timeout=4) as r:
                    data = json.loads(r.read().decode("utf-8", errors="ignore"))
                thumb = ((data.get("thumbnail") or {}).get("source") or "").strip()
                orig = ((data.get("originalimage") or {}).get("source") or "").strip()
                img = thumb or orig
                if img.startswith("http") and img not in pool:
                    pool.append(img)
            except Exception:
                continue

    _POOL_CACHE[cache_key] = pool
    return pool


def resolve_image(entry_img: str, title_for_entity: str, item_seed: str, category: str, outlet: str) -> tuple:
    img = (entry_img or "").strip()
    if img and not img.startswith("data:image/svg+xml"):
        return img, False

    wiki_title, commons_query = match_entity(title_for_entity)
    if commons_query or wiki_title:
        pool = fetch_commons_pool(commons_query, wiki_title)
        if pool:
            idx = int(hashlib.md5(item_seed.encode("utf-8")).hexdigest(), 16) % len(pool)
            return pool[idx], True

    return make_svg_fallback(category, outlet), False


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
    pool_filled = 0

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
                title = tr_title
                if bullets:
                    tr_b0 = tr_translate(bullets[0], src_lang)
                    if tr_b0 and not is_error_text(tr_b0):
                        bullets[0] = tr_b0
                    item["bullets"] = bullets
                retranslated += 1

        cat = item.get("category") or "Dünya Futbol Gündemi"
        outlet = item.get("outlet") or "SporGündem"
        seed = str(item.get("id") or item["url"])
        cur_img = (item.get("image") or "").strip()
        # Eski tekil Wikipedia görsellerini de havuzdan dağıtmak için sıfırla
        if "upload.wikimedia.org" in cur_img and "commons" not in cur_img.lower():
            cur_img = ""
        new_img, used_pool = resolve_image(cur_img, title, seed, cat, outlet)
        item["image"] = new_img
        if used_pool:
            pool_filled += 1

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
                summary_raw = clean_text(entry.get("summary") or "")
                title_tr = tr_translate(raw_title, src_lang) or raw_title
                summary_tr = (tr_translate(summary_raw[:220], src_lang) or summary_raw[:220]) if summary_raw else title_tr
                item_id = hashlib.md5(link.encode("utf-8")).hexdigest()[:16]
                image, used_pool = resolve_image(
                    extract_image(entry),
                    f"{raw_title} {title_tr}",
                    item_id,
                    category,
                    outlet,
                )
                if used_pool:
                    pool_filled += 1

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
        f"retranslated={retranslated} pool_filled={pool_filled} added={added} "
        f"total={len(items)} gt_fails={_GT_FAILS} mm_fails={_MM_FAILS} now_tr={NOW_STR}"
    )


if __name__ == "__main__":
    main()
