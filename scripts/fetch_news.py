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
    "Salih Özcan", "Salih Ozcan",
    "Semih Kılıçsoy",
]

TURKISH_CLUBS = [
    "galatasaray", "fenerbahce", "fenerbahçe",
    "besiktas", "beşiktaş", "trabzonspor",
    "süper lig", "super lig",
]

PLAYER_QUERY_CORE = (
    '("Arda Guler" OR "Arda Güler" OR "Kenan Yildiz" OR "Kenan Yıldız" '
    'OR "Hakan Calhanoglu" OR "Ferdi Kadioglu" OR "Orkun Kokcu" '
    'OR "Kerem Akturkoglu" OR "Can Uzun" OR "Zeki Celik" '
    'OR "Merih Demiral" OR "Enes Unal" OR "Altay Bayindir" OR "Eren Dinkci")'
)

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
