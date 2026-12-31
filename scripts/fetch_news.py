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

BAD_IMG_WORDS = (
    "funeral", "cemetery", "grave", "soldier", "military", "memorial",
    "war", "coffin", "ceremony", "cenaze", "sehit", "şehit", "asker",
    "toren", "tören", "flag", "coat_of_arms", "logo", "map", "google",
)

BAD_MARKERS = (
    "INVALID SOURCE LANGUAGE",
    "MYMEMORY WARNING",
    "LANGPAIR=",
    "RFC3066",
)

BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9,tr;q=0.8",
}

_CACHE = {}
_URL_CACHE = {}
_OG_CACHE = {}
_OG_CHECKS = 0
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


def resolve_article_url(url: str) -> str:
    u = (url or "").strip()
    if not u.startswith("http") or "news.google.com" not in u:
        return u
    if u in _URL_CACHE:
        return _URL_CACHE[u]

    m = re.search(r"/articles/([A-Za-z0-9_-]+)", u)
    if m:
        token = m.group(1)
        pad = "=" * (-len(token) % 4)
        try:
            raw = base64.urlsafe_b64decode(token + pad)
            for cand in re.findall(rb"https?://[A-Za-z0-9./_%?=&-]+", raw):
                s = cand.decode("utf-8", errors="ignore")
                if "google.com" not in s:
                    _URL_CACHE[u] = s
                    return s
        except Exception:
            pass

    try:
        req = urllib.request.Request(u, headers=BROWSER_HEADERS)
        with urllib.request.urlopen(req, timeout=5) as r:
            final_url = r.geturl() or u
            body = r.read(40000).decode("utf-8", errors="ignore")
            if "google.com" not in final_url:
                _URL_CACHE[u] = final_url
                return final_url
            for pat in (
                r'data-n-au=["\']([^"\']+)["\']',
                r'<a[^>]+href=["\'](https?://[^"\']+)["\']',
            ):
                for match in re.findall(pat, body):
                    cand = html.unescape(match)
                    if "google.com" not in cand and "gstatic.com" not in cand:
                        _URL_CACHE[u] = cand
                        return cand
    except Exception:
        pass

    _URL_CACHE[u] = u
    return u


def fetch_og_image(article_url: str) -> str:
    global _OG_CHECKS
    url = (article_url or "").strip()
    if not url.startswith("http") or "news.google.com" in url:
        return ""
    if url in _OG_CACHE:
        return _OG_CACHE[url]
    if _OG_CHECKS >= 120:
        return ""
    _OG_CHECKS += 1

    try:
        hdrs = dict(BROWSER_HEADERS)
        hdrs["Referer"] = urllib.parse.urljoin(url, "/")
        req = urllib.request.Request(url, headers=hdrs)
        with urllib.request.urlopen(req, timeout=5) as r:
            page = r.read(160000).decode("utf-8", errors="ignore")
        for pat in (
            r'<meta[^>]+property=["\']og:image(?::secure_url)?["\'][^>]+content=["\']([^"\']+)["\']',
            r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image(?::secure_url)?["\']',
            r'<meta[^>]+name=["\']twitter:image(?::src)?["\'][^>]+content=["\']([^"\']+)["\']',
            r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+name=["\']twitter:image(?::src)?["\']',
        ):
            m = re.search(pat, page, re.I)
            if m:
                img = html.unescape(m.group(1)).strip()
                if img.startswith("//"):
                    img = "https:" + img
                elif img.startswith("/"):
                    img = urllib.parse.urljoin(url, img)
                if img.startswith("http") and not is_bad_image_url(img):
                    _OG_CACHE[url] = img
                    return img
    except Exception:
        pass

    _OG_CACHE[url] = ""
    return ""


def pick_source_image(entry_img: str, article_url: str, used_images: set) -> tuple:
    img = (entry_img or "").strip()
    if img and not is_bad_image_url(img) and "wikimedia.org" not in img.lower():
        if img not in used_images:
            used_images.add(img)
            return img, "rss"
        return "", "dup"

    og_img = fetch_og_image(article_url)
    if og_img and "wikimedia.org" not in og_img.lower():
        if og_img not in used_images:
            used_images.add(og_img)
            return og_img, "og"
        return "", "dup"

    return "", "none"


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
    used_images = set()
    purged = 0
    retranslated = 0
    og_filled = 0
    cleared_wiki = 0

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

        raw_url = str(item.get("url") or "").strip()
        resolved_url = resolve_article_url(raw_url)
        item["url"] = resolved_url

        cur_img = (item.get("image") or "").strip()
        if is_bad_image_url(cur_img) or "wikimedia.org" in cur_img.lower():
            cur_img = ""
            cleared_wiki += 1

        if cur_img and cur_img not in used_images:
            used_images.add(cur_img)
            item["image"] = cur_img
        else:
            og_img, kind = pick_source_image("", resolved_url, used_images)
            item["image"] = og_img
            if kind == "og":
                og_filled += 1

        by_url[resolved_url] = item

    added = 0
    fetched_ok = 0

    for outlet, category, url, src_lang in FEEDS:
        try:
            parsed = feedparser.parse(url)
            entries = parsed.entries or []
            if entries:
                fetched_ok += 1
            for entry in entries[:6]:
                raw_link = (entry.get("link") or "").strip()
                raw_title = clean_text(entry.get("title") or "")
                if not raw_link or not raw_title or is_error_text(raw_title):
                    continue
                link = resolve_article_url(raw_link)
                if link in by_url or raw_link in by_url:
                    continue
                summary_raw = clean_text(entry.get("summary") or "")
                title_tr = tr_translate(raw_title, src_lang) or raw_title
                summary_tr = (tr_translate(summary_raw[:220], src_lang) or summary_raw[:220]) if summary_raw else title_tr
                item_id = hashlib.md5(link.encode("utf-8")).hexdigest()[:16]

                image, kind = pick_source_image(extract_image(entry), link, used_images)
                if kind == "og":
                    og_filled += 1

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
        f"retranslated={retranslated} cleared_wiki={cleared_wiki} og_filled={og_filled} "
        f"unique_imgs={len(used_images)} added={added} total={len(items)} "
        f"gt_fails={_GT_FAILS} mm_fails={_MM_FAILS} now_tr={NOW_STR}"
    )


if __name__ == "__main__":
    main()
