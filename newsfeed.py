"""News and Reddit scanning plus stock-mention detection. No Streamlit imports.
Google News RSS needs no key. Reddit works with API credentials (recommended); without them
it tries Reddit's public JSON, which is often blocked from cloud servers."""
import datetime as dt
import html
import re
import xml.etree.ElementTree as ET
from urllib.parse import quote

import numpy as np
import pandas as pd
import requests

from screener import norm

UA = {"User-Agent": "Mozilla/5.0 (compatible; nse-market-lab/1.0)"}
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


def reddit_posts(subs, creds=None, limit=30):
    posts, errors, headers = [], [], dict(UA)
    base, suffix = "https://www.reddit.com", ".json"
    if creds:
        try:
            r = requests.post("https://www.reddit.com/api/v1/access_token", auth=(creds["id"], creds["secret"]),
                              data={"grant_type": "client_credentials"}, headers=UA, timeout=15)
            r.raise_for_status()
            headers["Authorization"] = "bearer " + r.json()["access_token"]
            base, suffix = "https://oauth.reddit.com", ""
        except Exception as e:
            errors.append(f"Reddit login failed ({e}); trying the public endpoint")
    for sub in subs:
        try:
            r = requests.get(f"{base}/r/{sub}/hot{suffix}", params={"limit": limit}, headers=headers, timeout=15)
            r.raise_for_status()
            for ch in r.json()["data"]["children"]:
                d = ch["data"]
                body = (d.get("selftext") or "")[:400]
                posts.append(dict(kind="reddit", title=d.get("title", ""), text=f"{d.get('title', '')} {body}",
                                  link="https://reddit.com" + d.get("permalink", ""), source=f"r/{sub}",
                                  score=int(d.get("score", 0)), time=""))
        except Exception as e:
            errors.append(f"r/{sub}: {e}")
    return posts, errors


def sentiment(text):
    words = re.findall(r"[a-z]+", text.lower())
    p, n = sum(w in POS for w in words), sum(w in NEG for w in words)
    return (p - n) / (p + n) if (p + n) else 0.0


def is_order_win(text):
    return bool(ORDER_NOUN.search(text) and ORDER_VERB.search(text))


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
        for sym in find_mentions(it["text"], names, symbols, region):
            r = rows.setdefault(sym, dict(symbol=sym, company=company.get(sym, ""), news=0, reddit=0,
                                          reddit_score=0, sent=[], order_win=False, heads=[]))
            if it["kind"] == "news":
                r["news"] += 1
            else:
                r["reddit"] += 1
                r["reddit_score"] += it["score"]
            r["sent"].append(s_)
            r["order_win"] |= order
            r["heads"].append(it)
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows.values())
    df["buzz"] = df["news"] + 2 * df["reddit"]
    df["sentiment"] = df["sent"].apply(lambda x: round(float(np.mean(x)), 2))
    return df.sort_values(["buzz", "reddit_score"], ascending=False).drop(columns="sent").reset_index(drop=True)
