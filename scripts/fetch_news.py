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

# (regex, wiki_slug, commons_query)
ENTITY_PROFILES = [
    (r"\bkenan\s+y[iı]ld[iı]z\b|\byildiz\b", "Kenan_Y%C4%B1ld%C4%B1z", "Kenan Yildiz"),
    (r"\barda\s+g[uü]ler\b|\bguler\b", "Arda_G%C3%BCler", "Arda Guler"),
    (r"\bhakan\s+[cç]alhano[gğ]lu\b", "Hakan_%C3%87alhano%C4%9Flu", "Hakan Calhanoglu"),
    (r"\borkun\s+k[oö]k[cç][uü]\b", "Orkun_K%C3%B6k%C3%A7%C3%BC", "Orkun Kokcu"),
    (r"\bkerem\s+akt[uü]rko[gğ]lu\b", "Kerem_Akt%C3%BCrko%C4%9Flu", "Kerem Akturkoglu"),
    (r"\bferdi\s+kad[iı]o[gğ]lu\b", "Ferdi_Kad%C4%B1o%C4%9Flu", "Ferdi Kadioglu"),
    (r"\bmourinho\b", "Jos%C3%A9_Mourinho", "Jose Mourinho"),
    (r"\bcristiano\s+ronaldo\b|\bronaldo\b", "Cristiano_Ronaldo", "Cristiano Ronaldo"),
    (r"\blionel\s+messi\b|\bmessi\b", "Lionel_Messi", "Lionel Messi"),
    (r"\bkylian\s+mbapp[eé]\b|\bmbappe\b", "Kylian_Mbapp%C3%A9", "Kylian Mbappe"),
    (r"\bvin[ií]cius\b", "Vin%C3%ADcius_J%C3%BAnior", "Vinicius Junior"),
    (r"\bbellingham\b", "Jude_Bellingham", "Jude Bellingham"),
    (r"\bhaal+and\b|\bhaaland\b", "Erling_Haaland", "Erling Haaland"),
    (r"\bcarreras\b", "%C3%81lvaro_Carreras", "Alvaro Carreras"),
    (r"\breal\s+madrid\b", "Real_Madrid_CF", "Real Madrid player"),
    (r"\bjuventus\b", "Juventus_FC", "Juventus player"),
    (r"\bbarcelona\b", "FC_Barcelona", "Barcelona player"),
    (r"\bac\s+milan\b|\bmilan\b", "AC_Milan", "AC Milan player"),
    (r"\binter\b", "Inter_Milan", "Inter Milan player"),
    (r"\barsenal\b", "Arsenal_F.C.", "Arsenal player"),
    (r"\bpsg\b|paris\s+saint-germain", "Paris_Saint-Germain_F.C.", "Paris Saint-Germain player"),
    (r"\bgalatasaray\b", "Galatasaray_S.K._(football)", "Galatasaray football"),
    (r"\bfenerbah[cç]e\b", "Fenerbah%C3%A7e_S.K._(football)", "Fenerbahce football"),
    (r"\bbe[sş]ikta[sş]\b", "Be%C5%9Fikta%C5%9F_J.K.", "Besiktas football"),
    (r"\btrabzonspor\b", "Trabzonspor", "Trabzonspor football"),
]

CATEGORY_PROFILES = {
    "Dış Basında Türkler": ("Turkey_national_football_team", "Turkey national football team player"),
    "Kulüplerimiz Avrupa'da": ("UEFA_Champions_League", "UEFA Champions League football player"),
    "Transfer Radarı": ("Transfer_(association_football)", "football player transfer"),
    "Dünya Futbol Gündemi": ("Association_football", "football player match"),
}

BAD_IMG_WORDS = (
    "funeral", "cemetery", "grave", "soldier", "military", "memorial",
    "war", "coffin", "ceremony", "cenaze", "sehit", "şehit", "asker",
    "toren", "tören", "flag", "coat_of_arms", "logo", "map", "google",
    "icon", "avatar", "sprite", "seats", "seat", "tribune", "interior",
    "hall", "press_room", "locker", "ticket", "museum", "stands",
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
_POOL_CACHE = {}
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

    _URL_CACHE[u] = u
    return u


def fetch_og_image(article_url: str) -> str:
    global _OG_CHECKS
    url = (article_url or "").strip()
    if not url.startswith("http") or "news.google.com" in url:
        return ""
    if url in _OG_CACHE:
        return _OG_CACHE[url]
    if _OG_CHECKS >= 80:
        return ""
    _OG_CHECKS += 1

    try:
        hdrs = dict(BROWSER_HEADERS)
        hdrs["Referer"] = urllib.parse.urljoin(url, "/")
        req = urllib.request.Request(url, headers=hdrs)
        with urllib.request.urlopen(req, timeout=4) as r:
            page = r.read(140000).decode("utf-8", errors="ignore")
        for pat in (
            r'<meta[^>]+property=["\']og:image(?::secure_url)?["\'][^>]+content=["\']([^"\']+)["\']',
            r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image(?::secure_url)?["\']',
            r'<meta[^>]+name=["\']twitter:image(?::src)?["\'][^>]+content=["\']([^"\']+)["\']',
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


def fetch_wiki_image(slug: str) -> str:
    if not slug:
        return ""
    headers = {"User-Agent": "SporGundemBot/1.0 (https://futbolgundem.github.io/sporgundems/)"}
    for lang in ("en", "tr"):
        try:
            url = f"https://{lang}.wikipedia.org/api/rest_v1/page/summary/{slug}"
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=4) as r:
                data = json.loads(r.read().decode("utf-8", errors="ignore"))
            thumb = ((data.get("thumbnail") or {}).get("source") or "").strip()
            orig = ((data.get("originalimage") or {}).get("source") or "").strip()
            img = thumb or orig
            if img.startswith("http") and not is_bad_image_url(img):
                return img
        except Exception:
            continue
    return ""


def fetch_commons_pool(query: str) -> list:
    if query in _POOL_CACHE:
        return _POOL_CACHE[query]
    pool = []
    headers = {"User-Agent": "SporGundemBot/1.0 (https://futbolgundem.github.io/sporgundems/)"}
    try:
        params = urllib.parse.urlencode({
            "action": "query",
            "list": "search",
            "srnamespace": "6",
            "srsearch": query,
            "srlimit": "12",
            "format": "json",
        })
        req = urllib.request.Request(f"https://commons.wikimedia.org/w/api.php?{params}", headers=headers)
        with urllib.request.urlopen(req, timeout=5) as r:
            data = json.loads(r.read().decode("utf-8", errors="ignore"))
        titles = [
            row.get("title") for row in ((data.get("query") or {}).get("search") or [])
            if row.get("title") and not is_bad_image_url(row.get("title"))
        ]
        if titles:
            iparams = urllib.parse.urlencode({
                "action": "query",
                "titles": "|".join(titles[:10]),
                "prop": "imageinfo",
                "iiprop": "url|mime|width|height",
                "iiurlwidth": "960",
                "format": "json",
            })
            ireq = urllib.request.Request(f"https://commons.wikimedia.org/w/api.php?{iparams}", headers=headers)
            with urllib.request.urlopen(ireq, timeout=5) as r:
                idata = json.loads(r.read().decode("utf-8", errors="ignore"))
            for page in ((idata.get("query") or {}).get("pages") or {}).values():
                infos = page.get("imageinfo") or []
                if not infos:
                    continue
                info = infos[0]
                mime = str(info.get("mime") or "").lower()
                if "svg" in mime or "tiff" in mime:
                    continue
                width = int(info.get("width") or 0)
                height = int(info.get("height") or 0)
                if width and width < 320:
                    continue
                if width and height and height > width * 1.85:
                    continue
                img = (info.get("thumburl") or info.get("url") or "").strip()
                if img.startswith("http") and not is_bad_image_url(img) and img not in pool:
                    pool.append(img)
    except Exception:
        pass
    _POOL_CACHE[query] = pool
    return pool


def pick_entity_image(title: str, category: str, seed: str, img_counts: dict) -> str:
    hay = (title or "").lower()
    matched_slug, matched_query = CATEGORY_PROFILES.get(
        category, ("Association_football", "football player match")
    )
    for pat, slug, q in ENTITY_PROFILES:
        if re.search(pat, hay, re.I):
            matched_slug, matched_query = slug, q
            break

    candidates = []
    wiki_img = fetch_wiki_image(matched_slug)
    if wiki_img:
        candidates.append(wiki_img)

    pool = fetch_commons_pool(matched_query)
    if not pool:
        pool = fetch_commons_pool("football player match")
    for p in pool:
        if p not in candidates:
            candidates.append(p)

    if not candidates:
        return ""

    start = int(hashlib.md5(seed.encode("utf-8")).hexdigest(), 16) % len(candidates)
    ordered = candidates[start:] + candidates[:start]
    return min(ordered, key=lambda u: img_counts.get(u, 0))


def resolve_item_image(entry_img: str, article_url: str, title: str, category: str, seed: str, cur_img: str, img_counts: dict) -> tuple:
    for cand in (entry_img, cur_img):
        c = (cand or "").strip()
        if c and not is_bad_image_url(c):
            img_counts[c] = img_counts.get(c, 0) + 1
            return c, "keep"

    og = fetch_og_image(article_url)
    if og:
        img_counts[og] = img_counts.get(og, 0) + 1
        return og, "og"

    entity_img = pick_entity_image(title, category, seed, img_counts)
    if entity_img:
        img_counts[entity_img] = img_counts.get(entity_img, 0) + 1
        return entity_img, "entity"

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
    img_counts = {}
    purged = 0
    retranslated = 0
    og_filled = 0
    entity_filled = 0
    refreshed_bad = 0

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
        if is_bad_image_url(cur_img):
            cur_img = ""
            refreshed_bad += 1

        cat = item.get("category") or "Dünya Futbol Gündemi"
        seed = str(item.get("id") or resolved_url)
        img, kind = resolve_item_image("", resolved_url, title, cat, seed, cur_img, img_counts)
        item["image"] = img
        if kind == "og":
            og_filled += 1
        elif kind == "entity":
            entity_filled += 1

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

                img, kind = resolve_item_image(extract_image(entry), link, f"{raw_title} {title_tr}", category, item_id, "", img_counts)
                if kind == "og":
                    og_filled += 1
                elif kind == "entity":
                    entity_filled += 1

                by_url[link] = {
                    "id": item_id,
                    "title": title_tr,
                    "outlet": outlet,
                    "category": category,
                    "source": outlet,
                    "tone": "Nötr",
                    "published_at": parse_pub_date(entry),
                    "image": img,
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
        f"retranslated={retranslated} refreshed_bad={refreshed_bad} "
        f"og_filled={og_filled} entity_filled={entity_filled} "
        f"unique_imgs={len(img_counts)} added={added} total={len(items)} "
        f"gt_fails={_GT_FAILS} mm_fails={_MM_FAILS} now_tr={NOW_STR}"
    )


if __name__ == "__main__":
    main()
