"""News scanning (Google News, publisher feeds, Groww) plus stock-mention detection. No Streamlit imports.
Google News RSS needs no key."""
import datetime as dt
import html
import re
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin
import xml.etree.ElementTree as ET
from urllib.parse import quote

import numpy as np
import pandas as pd
import requests

from screener import norm

UA = {"User-Agent": "Mozilla/5.0 (compatible; nse-market-lab/1.0)"}
BROWSER_UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
              "Accept-Language": "en-IN,en;q=0.9"}
GROWW_URL = "https://groww.in/market-news/stocks"
# Public publisher feeds. Addresses change now and then, so every feed fails on its own and is reported.
RSS_FEEDS = {
    "IN": {"Economic Times Markets": "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms",
           "ET Stocks": "https://economictimes.indiatimes.com/markets/stocks/rssfeeds/2146842.cms",
           "Moneycontrol Top News": "https://www.moneycontrol.com/rss/MCtopnews.xml",
           "Moneycontrol Buzzing Stocks": "https://www.moneycontrol.com/rss/buzzingstocks.xml",
           "Moneycontrol Market Reports": "https://www.moneycontrol.com/rss/marketreports.xml",
           "Mint Markets": "https://www.livemint.com/rss/markets",
           "Business Standard Markets": "https://www.business-standard.com/rss/markets-106.rss",
           "BusinessLine Markets": "https://www.thehindubusinessline.com/markets/stock-markets/feeder/default.rss"},
    "US": {"CNBC Markets": "https://www.cnbc.com/id/10000664/device/rss/rss.html",
           "Yahoo Finance": "https://finance.yahoo.com/news/rssindex",
           "MarketWatch Top Stories": "https://feeds.content.dowjones.io/public/rss/mw_topstories",
           "Seeking Alpha Market Currents": "https://seekingalpha.com/market_currents.xml"}}
LOCALE = {"IN": ("en-IN", "IN", "IN:en"), "US": ("en-US", "US", "US:en")}
POS = {"surge", "surges", "jump", "jumps", "rally", "rallies", "beat", "beats", "record", "wins", "bags", "secures",
       "upgrade", "upgrades", "gain", "gains", "soar", "soars", "strong", "growth", "profit", "bullish", "breakout",
       "buy", "outperform", "order", "approval", "raises"}
NEG = {"fall", "falls", "plunge", "plunges", "slump", "crash", "probe", "fraud", "downgrade", "downgrades", "loss",
       "losses", "cut", "cuts", "miss", "misses", "penalty", "default", "bearish", "sell", "weak", "lawsuit",
       "resigns", "raid", "ban", "decline", "declines", "warning"}
STOP = {"NSE", "BSE", "FII", "DII", "IPO", "SIP", "GDP", "RBI", "USA", "ETF", "CEO", "EPS", "PAT", "SEBI", "LTD",
        "NIFTY", "SENSEX", "INR", "USD", "GST", "FPI", "MCX", "NYSE", "FOMC", "CPI", "AND", "THE", "FOR", "YOY", "QOQ"}
GENERIC_FIRST = {"national", "international", "indian", "general", "united", "global", "bharat", "universal", "state",
                 "central", "first", "power", "steel", "south", "north", "india", "american", "digital"}
ORDER_NOUN = re.compile(r"\b(order|orders|contract|contracts|awarded|mandate)\b", re.I)
ORDER_VERB = re.compile(r"\b(bag|bags|bagged|win|wins|won|secure|secures|secured|receive|receives|received|lands|"
                        r"awarded|worth|crore|cr)\b", re.I)

EVENT_RULES = [
    ("Earnings", re.compile(r"\b(q[1-4]|fy\d{2}|results?|earnings?|pat|ebitda|profit|revenue|guidance|margin)\b", re.I)),
    ("Big Orders", re.compile(r"\b(crore|cr\b|worth|order\s+book|l1\s+bidder|bag[a-z]*\s+order|orders?)\b", re.I)),
    ("New Deal", re.compile(r"\b(deal|mou|partnership|agreement|contract|awarded|mandate|jv|joint\s+venture)\b", re.I)),
    ("Dividends", re.compile(r"\b(dividend|interim\s+div|special\s+div|bonus\s+issue|buyback)\b", re.I)),
    ("PEAD", re.compile(r"\b(gap\s+up|post-earnings|beats?\s+estimates|surge[sd]?\s+on\s+results)\b", re.I)),
    ("Demerger", re.compile(r"\b(demerg[a-z]*|spin-?off|spinoff|hive-?off|separate\s+listing)\b", re.I)),
    ("Mergers", re.compile(r"\b(merg[a-z]*|acquir[a-z]*|acquisition|takeover|amalgamation|stake\s+buy)\b", re.I)),
    ("Splits", re.compile(r"\b(stock\s+split|split\s+ratio|face\s+value|sub-?division)\b", re.I)),
]


def google_news(query, region="IN", days=3, limit=40):
    hl, gl, ceid = LOCALE[region]
    url = (f"https://news.google.com/rss/search?q={quote(f'{query} when:{days}d')}"
           f"&hl={hl}&gl={gl}&ceid={ceid}")
    r = requests.get(url, headers=UA, timeout=15)
    r.raise_for_status()
    out = []
    for it in list(ET.fromstring(r.content).iter("item"))[:limit]:
        title = html.unescape(it.findtext("title") or "")
        head, _, src = title.rpartition(" - ")
        out.append(dict(kind="news", title=head or title, text=head or title, link=it.findtext("link") or "",
                        source=src or "news", score=0, time=it.findtext("pubDate") or ""))
    return out


def _age_days(pub):
    try:
        t = parsedate_to_datetime(pub) if "," in pub or "GMT" in pub else dt.datetime.fromisoformat(pub.replace("Z", "+00:00"))
        if t.tzinfo is None:
            t = t.replace(tzinfo=dt.timezone.utc)
        return (dt.datetime.now(dt.timezone.utc) - t).total_seconds() / 86400
    except Exception:
        return None


def rss_feed(url, name, days=3, limit=40):
    r = requests.get(url, headers=BROWSER_UA, timeout=15)
    r.raise_for_status()
    root = ET.fromstring(r.content)
    atom = "{http://www.w3.org/2005/Atom}"
    out = []
    for it in list(root.iter("item")) + list(root.iter(atom + "entry")):
        title = html.unescape((it.findtext("title") or it.findtext(atom + "title") or "")).strip()
        link = it.findtext("link") or ""
        if not link:
            le = it.find(atom + "link")
            link = le.get("href", "") if le is not None else ""
        pub = it.findtext("pubDate") or it.findtext(atom + "updated") or it.findtext(atom + "published") or ""
        age = _age_days(pub) if pub else None
        if title and (age is None or age <= days):
            out.append(dict(kind="news", title=title, text=title, link=link.strip(), source=name, score=0, time=pub))
        if len(out) >= limit:
            break
    return out


def _groww_age_days(txt):
    m = re.match(r"^(\d+)\s+(minute|hour|day|week|month)s?\s+ago$", txt.strip(), re.I)
    if not m:
        return None
    n, unit = int(m.group(1)), m.group(2).lower()
    return n * {"minute": 1 / 1440, "hour": 1 / 24, "day": 1, "week": 7, "month": 30}[unit]


def parse_groww_html(page):
    """Groww 'Stocks in news today': company name, summary ending 'Source: X', then '29 minutes ago'."""
    from lxml import html as LH
    tree = LH.fromstring(page)
    links = {}
    for a in tree.iter("a"):
        href, txt = a.get("href", ""), (a.text_content() or "").strip()
        if "/market-news" in href and txt:
            links.setdefault(txt, href)
    texts = [t.strip() for t in tree.itertext() if t and t.strip()]
    items = []
    for k, t in enumerate(texts):
        m = re.match(r"^(.*\S)\s+Source:\s*(.+)$", t, re.S)
        if m:
            summary, src, j = m.group(1), m.group(2).strip(), k - 1
        elif t.startswith("Source:") and k > 0:
            summary, src, j = texts[k - 1], t[7:].strip(), k - 2
        else:
            continue
        while j >= 0 and re.match(r"^[-+]?\d+(\.\d+)?%$", texts[j]):
            j -= 1
        company = texts[j] if j >= 0 else ""
        when = next((texts[x] for x in (k + 1, k + 2) if x < len(texts) and re.search(r"\bago\b", texts[x])), "")
        href = links.get(company, "")
        items.append(dict(kind="news", title=summary[:220], text=f"{company}. {summary}", company=company,
                          link=urljoin("https://groww.in", href) if href else GROWW_URL,
                          source=f"Groww ({src})", score=0, time=when, age_days=_groww_age_days(when)))
    return items


def groww_news(limit=60):
    r = requests.get(GROWW_URL, headers=BROWSER_UA, timeout=20)
    r.raise_for_status()
    return parse_groww_html(r.text)[:limit]


def sentiment(text):
    words = re.findall(r"[a-z]+", text.lower())
    p, n = sum(w in POS for w in words), sum(w in NEG for w in words)
    return (p - n) / (p + n) if (p + n) else 0.0


def is_order_win(text):
    return bool(ORDER_NOUN.search(text) and ORDER_VERB.search(text))


def classify_event(text):
    t = (text or "").strip()
    for label, pat in EVENT_RULES:
        if pat.search(t):
            return label
    return "Other"


def one_line_event_summary(sym, company, heads, sentiment_val=0.0):
    titles = [h.get("title", "").strip() for h in (heads or []) if h.get("title")]
    blob = " | ".join(titles[:4])
    ev = classify_event(blob)
    lead = titles[0] if titles else "No headline detail"
    lead = re.sub(r"\s+", " ", lead).strip()
    if len(lead) > 110:
        lead = lead[:107].rstrip() + "..."
    tone = "pos" if sentiment_val > 0.15 else ("neg" if sentiment_val < -0.15 else "neu")
    label_name = company or sym
    return f"[{ev}] {label_name} ({sym}) — {lead} ({tone}, {len(titles)} item(s))"


def build_names(universe):
    names = {}
    firsts = {}
    for c, s in zip(universe["Company"], universe["Symbol"]):
        n = norm(c)
        if len(n) >= 4:
            names[n] = s
        firsts.setdefault(n.split(" ")[0] if n else "", set()).add(s)
    for w, ss in firsts.items():
        if len(ss) == 1 and len(w) >= 7 and w not in GENERIC_FIRST:
            names.setdefault(w, next(iter(ss)))
    return names


def find_mentions(text, names, symbols, region="IN"):
    found = set()
    for m in re.findall(r"\$([A-Za-z]{1,5})\b", text):
        if m.upper() in symbols:
            found.add(m.upper())
    if region == "IN":
        for tok in re.findall(r"\b[A-Z]{3,12}\b", text):
            if tok in symbols and tok not in STOP:
                found.add(tok)
    padded = f" {norm(text)} "
    for n, s in names.items():
        if f" {n} " in padded:
            found.add(s)
    return found


def aggregate(items, universe, region="IN"):
    if universe is None or not len(universe):
        return pd.DataFrame()
    names, symbols = build_names(universe), set(universe["Symbol"])
    company = dict(zip(universe["Symbol"], universe["Company"]))
    rows = {}
    for it in items:
        s_ = sentiment(it["title"])
        order = is_order_win(it["title"])
        found = find_mentions(it["text"], names, symbols, region) | set(it.get("symbols") or [])
        for sym in found:
            r = rows.setdefault(sym, dict(symbol=sym, company=company.get(sym) or it.get("company", ""), news=0,
                                          sent=[], order_win=False, heads=[], srcs=set()))
            r["news"] += 1
            r["sent"].append(s_)
            r["order_win"] |= order
            r["heads"].append(it)
            r["srcs"].add(str(it["source"]).split(" (")[0])
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows.values())
    df["in_index"] = df["symbol"].isin(symbols)
    df["sources"] = df["srcs"].apply(len)
    df["buzz"] = df["news"] + df["sources"]
    df["sentiment"] = df["sent"].apply(lambda x: round(float(np.mean(x)), 2))
    df["event_type"] = df.apply(lambda r: classify_event(" ".join(h.get("title", "") for h in r["heads"])), axis=1)
    df["event_summary"] = df.apply(
        lambda r: one_line_event_summary(r["symbol"], r["company"], r["heads"], r["sentiment"]), axis=1
    )
    return (df.sort_values(["buzz", "sources"], ascending=False)
            .drop(columns=["sent", "srcs"]).reset_index(drop=True))
