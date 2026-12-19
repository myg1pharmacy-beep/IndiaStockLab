"""Turns a stock's headlines (plus price moves and company actions) into event tags and a one-line summary.
Rule based and deliberately simple: edit the patterns below to change what counts as each event.
No Streamlit imports."""
import re

# code, label, icon, regex. Order here is the order events are shown in.
EVENTS = [
    ("earnings", "Earnings", "📊", r"\b(q[1-4]( ?fy ?\d{2})?|quarter(ly)?|results?|earnings|net profit|pat|profit (jumps?|rises?|falls?|surges?|declines?|slumps?|up|down)|revenue|ebitda|margins?|eps|beats? estimates|misses? estimates)\b"),
    ("order", "Big order", "🧾", r"(\b(bags?|bagged|wins?|won|secures?|secured|receives?|received|lands?|awarded)\b[^.]{0,70}\b(orders?|contracts?)\b|\border (book|inflow|win)s?\b|letter of (intent|award)|\bloi\b|work order)"),
    ("deal", "New deal", "🤝", r"\b(signs?|signed|inks?|inked|pact|agreement|mou|partnership|tie-?up|collaborat\w+|joint venture|jv|strategic alliance)\b"),
    ("merger", "Merger / acquisition", "🧩", r"\b(merger|merges?|merged|amalgamat\w+|acquir\w+|acquisition|takeover|buyout|open offer|stake (buy|purchase|acquisition))\b"),
    ("demerger", "Demerger", "✂️", r"\b(demerge\w*|spin-?off|hive[sd]? off|carve-?out)\b"),
    ("dividend", "Dividend", "💰", r"\b(dividend|record date|ex-?date|payout)\b"),
    ("split", "Split / bonus", "🔀", r"\b(stock split|share split|sub-?division|bonus (issue|shares?)|bonus)\b"),
    ("buyback", "Buyback", "🔁", r"\bbuy-?back\b"),
    ("fundraise", "Fund raise", "🏦", r"\b(qip|rights issue|preferential (issue|allotment)|fund-?rais\w+|raises? (rs|₹|inr|\$)|ofs|offer for sale|ipo|ncds?|debentures?|fpo)\b"),
    ("pead", "PEAD", "🧲", r"(?!x)x"),                 # price based, filled from price data
    ("breakout", "Volume breakout", "🚀", r"(?!x)x"),  # price based
    ("rating", "Analyst view", "🎯", r"\b(upgrade[sd]?|downgrade[sd]?|target price|price target|initiates? coverage|buy rating|sell rating|overweight|underweight|outperform|brokerage)\b"),
    ("legal", "Regulatory / legal", "⚖️", r"\b(sebi|probe|penalty|fined?|raid|fraud|lawsuit|litigation|nclt|court|ed|cbi|show-?cause|insolvency|banned?)\b"),
    ("approval", "Approval / product", "💊", r"\b(approval|approves?|approved|usfda|fda|cdsco|launch(es|ed)?|patent|clearance)\b"),
    ("management", "Management", "👤", r"\b(resigns?|resigned|appoints?|appointed|steps? down|new (ceo|cfo|md)|chairman)\b"),
    ("capex", "Capex / expansion", "🏗️", r"\b(capex|capacity|expansion|new plant|greenfield|invests?|investment of)\b"),
    ("stake", "Stake / block deal", "📦", r"\b(bulk deal|block deal|promoter (sells?|buys?|stake)|pledge|stake sale|stake sold)\b"),
    ("guidance", "Guidance", "🔭", r"\b(guidance|outlook|forecasts?)\b"),
    ("news", "News", "📰", r"(?!x)x"),
]
RX = {code: re.compile(pat, re.I) for code, _, _, pat in EVENTS}
LABEL = {code: lab for code, lab, _, _ in EVENTS}
ICON = {code: ic for code, _, ic, _ in EVENTS}
ORDER = [code for code, _, _, _ in EVENTS]
UNIT = {"crore": "Cr", "cr": "Cr", "lakh": "lakh", "million": "M", "mn": "M", "billion": "B", "bn": "B"}
MONEY = re.compile(r"(₹|rs\.?|inr|\$|usd)\s?([\d,]+(?:\.\d+)?)\s?(crore|cr|lakh|million|mn|billion|bn)?\b", re.I)
PCT = re.compile(r"(profit|pat|net profit|revenue|sales|ebitda|eps|margin)s?[^.%]{0,45}?(\d+(?:\.\d+)?)\s?%", re.I)
DOWN = re.compile(r"\b(falls?|fell|declines?|drops?|slumps?|down|dips?|lower|plunges?)\b", re.I)
RATIO = re.compile(r"\b(\d+)\s?:\s?(\d+)\b")


def label_list():
    return [lab for code, lab, _, _ in EVENTS if code != "news"]


def classify(title):
    return [code for code in ORDER if code not in ("pead", "breakout", "news") and RX[code].search(title)]


def classify_titles(titles):
    """code -> list of the headlines that triggered it (only codes that fired)."""
    out = {}
    for t in titles:
        for code in classify(t):
            out.setdefault(code, []).append(t)
    return out


def money(text):
    m = MONEY.search(text)
    if not m:
        return ""
    cur = "$" if m.group(1).lower() in ("$", "usd") else "₹"
    unit = UNIT.get((m.group(3) or "").lower(), "")
    return f"{cur}{m.group(2)}{(' ' + unit) if unit else ''}"


def fact_for(code, title):
    if code in ("order", "deal", "merger", "fundraise", "capex", "buyback"):
        return money(title)
    if code == "earnings":
        m = PCT.search(title)
        if m:
            sign = "-" if DOWN.search(title) else "+"
            return f"{m.group(1).title()} {sign}{m.group(2)}%"
        return ""
    if code == "dividend":
        amt = money(title)
        return f"{amt}/share" if amt and re.search(r"per share|a share|/share", title, re.I) else amt
    if code == "split":
        m = RATIO.search(title)
        return f"{m.group(1)}:{m.group(2)}" if m else ""
    return ""


def shorten(text, n=90):
    text = " ".join(str(text).split())
    return text if len(text) <= n else text[:n - 1].rstrip() + "…"


def digest(by_code, extras=(), fallback_titles=()):
    """by_code: output of classify_titles. extras: (code, fact) from price data and company actions.
    Returns (codes, tags, one_line)."""
    facts = {}
    for code, titles in by_code.items():
        facts[code] = next((f for f in (fact_for(code, t) for t in titles) if f), "")
    for code, fact in extras:
        facts[code] = fact or facts.get(code, "")
    codes = [c for c in ORDER if c in facts]
    if not codes:
        codes = ["news"]
    parts = [f"{ICON[c]} {LABEL[c]}" + (f" ({facts[c]})" if facts.get(c) else "") for c in codes[:4]]
    head = ""
    for c in codes:
        if c in by_code:
            head = by_code[c][0]
            break
    if not head and fallback_titles:
        head = fallback_titles[0]
    line = " · ".join(parts) + (f' — "{shorten(head)}"' if head else "")
    tags = " · ".join(f"{ICON[c]} {LABEL[c]}" for c in codes[:6])
    return codes, tags, line
