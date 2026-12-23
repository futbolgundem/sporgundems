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
    r"the|and|with|from|after|into|over|thrash|late|point|ahead|live|report|update|"
    r"el|la|los|las|del|con|por|para|tras|ante|contra|"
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
    if TURKISH_MARKERS_RE.search(t):
        return False
    if not re.search(r"[ğüşıöçĞÜŞİÖÇ]", t) and re.search(r"[a-zA-Z]{4,}", t):
        return True
    return False


def _deep_google_tr(text: str) -> str:
    if not HAS_DEEP_TRANSLATOR:
        return ""
    for src in ("auto", "en", "es", "it", "de", "fr", "pt"):
        try:
            out = (GoogleTranslator(source=src, target="tr").translate(text[:900]) or "").strip()
            if out and out.lower() != text.lower():
                return out
        except Exception:
            continue
    return ""


def _deep_mymemory_tr(text: str) -> str:
    if not HAS_DEEP_TRANSLATOR:
        return ""
    return (MyMemoryTranslator(source="autodetect", target="tr-TR").translate(text[:450]) or "").strip()


def _gtx_tr(text: str) ->
