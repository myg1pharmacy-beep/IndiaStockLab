import io
import numpy as np
import pandas as pd
import requests
import streamlit as st
import yfinance as yf
import plotly.graph_objects as go
from plotly.subplots import make_subplots

import engine as E
import screener as S
import fundamentals as F
import datetime as dt
import json
import deals as D
import newsfeed as NF
import store as ST
import markethistory as MH
import ui as UI
import stockview as SV
import evalchart as EV
import html as htmllib
import uuid
from urllib.parse import urlparse

st.set_page_config(page_title="India Stock Lab", page_icon="📈", layout="wide")
UI.install_tooltips(st)
st.markdown(UI.CSS, unsafe_allow_html=True)

# ---- optional password gate (set APP_PASSWORD in Streamlit secrets) and saved data ----
try:
    _pw = st.secrets["APP_PASSWORD"]
except Exception:
    _pw = None
if _pw and not st.session_state.get("authed"):
    _entered = st.text_input("Password", type="password")
    if _entered == _pw:
        st.session_state["authed"] = True
        st.rerun()
    if _entered:
        st.error("Wrong password")
    st.stop()
if "db" not in st.session_state:
    st.session_state["db"] = ST.load()
db = st.session_state["db"]
db.setdefault("links", [])
db.setdefault("manual_analysis", [])
db.setdefault("buy_list", [])
db.setdefault("sell_list", [])

INDIA_MARKET = "India (NSE)"
US_MARKET = "US (NYSE / Nasdaq)"


def db_save():
    ST.save(db)


def _add_wl(sym):
    if ST.add_watch(db, market, sym):
        db_save()


def _add_list(list_key, sym, event_summary="", event_type="Other", note=""):
    sym = (sym or "").strip().upper()
    if not sym:
        return False
    lst = db.setdefault(list_key, [])
    existing = next((x for x in lst if x.get("symbol") == sym), None)
    entry = {
        "symbol": sym,
        "event_type": event_type or "Other",
        "event_summary": event_summary or (existing.get("event_summary", "") if existing else ""),
        "note": note or (existing.get("note", "") if existing else ""),
        "updated": dt.date.today().isoformat(),
    }
    if existing:
        existing.update(entry)
        return False
    lst.append(entry)
    return True

UA = {"User-Agent": "Mozilla/5.0"}
MARKET_RULES_NOTE = """
**Distribution day:** the index falls at least 0.2% on higher volume than the day before. A distribution day is counted for
25 sessions, dropped early if the index later closes 5% above it, and counted only since the current uptrend began.

**Confirmed uptrend to under pressure:** 6 distribution days. **To correction:** 7. (Calibrated against MarketSmith India's
Nifty dates; the 5-6 often quoted in books produced earlier signals than the website showed.)

**Correction to rally attempt:** the first up-close at least two sessions after the day of the latest low. Undercutting that low
during the day restarts the count; undercutting it during a rally attempt sends the market back to correction.

**Rally attempt to confirmed uptrend (follow-through day):** a gain of at least 1.25% on volume above the previous day, on the
fourth day of the attempt or later. The new uptrend starts the next day.

**Dates:** the status shown for a date is the one set by the previous day's close, so a signal on Friday starts on Saturday.

**Not verified:** how an 'under pressure' market returns to 'confirmed' without a new correction (it did not happen in the
31-Mar to 16-Oct-2026 sample). The app uses: 2 or fewer distribution days and a close at a 52-week high. Everything
before 31-Mar-2026 is also untested against the website. The thresholds were fitted to 11 transitions, so treat them as a close
approximation, not the website's exact formula.
"""
REGION = {"India (NSE)": "IN", "US (NYSE / Nasdaq)": "US"}
NEWS_GROUPS = {
    "IN": {"Google News: stocks and companies in the news": [
               "stocks in news today India", "companies in news NSE BSE", "stocks to watch today India",
               "bulk deal block deal NSE", "bags order worth crore", "quarterly results profit jumps NSE"],
           "Google News: business India news": ["business India news", "Indian markets Nifty Sensex news",
                                                "India corporate earnings news"]},
    "US": {"Google News: stocks in the news": ["stocks in the news today", "stocks to watch", "earnings beat shares surge",
                                               "stocks making big moves", "contract awarded shares jump"],
           "Google News: business and markets": ["business news markets", "Wall Street stocks news"]}}
PUBLISHER_LABEL = {"IN": "Publisher feeds (Economic Times, Moneycontrol, Mint, Business Standard, BusinessLine)",
                   "US": "Publisher feeds (CNBC, Yahoo Finance, MarketWatch, Seeking Alpha)"}
GROWW_LABEL = "Groww: stocks in news today"
TRADING_ONLY = {"Playbook"}
NAV = [("Guide", ["Start Here"]),
       ("Market Direction (US -> India)", ["Market Direction", "Global Overview", "Market Direction History"]),
       ("Research (always open)", ["Research Checklist", "News & Buzz", "Research", "RS Leaders", "Industry Groups",
                                   "CANSLIM Screen", "Base Patterns", "Manual Analysis", "Watchlist", "Stock Evaluation"]),
       ("Trading (confirmed uptrend only)", ["Playbook", "Positions"]),
       ("Data & Help", ["Favorite Links", "Saved Data", "Acronyms & Terms"])]
NIFTY500_URL = "https://niftyindices.com/IndexConstituent/ind_nifty500list.csv"
SP500_URL = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"
NDX_URL = "https://en.wikipedia.org/wiki/Nasdaq-100"

MARKETS = {
    "India (NSE)": dict(
        bench="^NSEI", bench_name="Nifty 50", suffix=".NS", cur="₹", unit="Cr", div=1e7,
        min_to=5.0, min_mcap=200.0, mcap_div=1e7, mcap_unit="Cr", capital=1_000_000, cap_step=50_000, cap_min=10_000,
        indices={"Nifty 50": "^NSEI", "BSE Sensex": "^BSESN", "Nifty Bank": "^NSEBANK", "Nifty 500": "^CRSLDX"},
        universes=["Nifty 500"], default_symbol="RELIANCE",
        default_watch="ASKAUTOLTD, AMIC, TEAMTECH, DPEL"),
    "US (NYSE / Nasdaq)": dict(
        bench="^GSPC", bench_name="S&P 500", suffix="", cur="$", unit="M", div=1e6,
        min_to=20.0, min_mcap=500.0, mcap_div=1e6, mcap_unit="M", capital=100_000, cap_step=5_000, cap_min=1_000,
        indices={"S&P 500": "^GSPC", "Nasdaq Composite": "^IXIC", "Dow Jones": "^DJI",
                 "NYSE Composite": "^NYA"},
        universes=["S&P 500", "Nasdaq-100", "S&P 500 + Nasdaq-100"], default_symbol="AAPL", default_watch="AAPL, NVDA, MSFT"),
}
# Yahoo often has no (or unreliable) index volume; fall back to a tracking ETF
VOL_PROXY = {"^BSESN": "NIFTYBEES.NS", "^NSEI": "NIFTYBEES.NS", "^NSEBANK": "BANKBEES.NS",
             "^GSPC": "SPY", "^IXIC": "QQQ", "^DJI": "DIA"}


# ------------------------------ DATA --------------------------------
@st.cache_data(ttl=3600, show_spinner=False)
def get_history(ticker, period="2y"):
    df = E.flatten(yf.download(ticker, period=period, auto_adjust=True, progress=False))
    return df.dropna(subset=["Close"])


@st.cache_data(ttl=3600, show_spinner=False)
def four_state(ticker):
    df = get_history(ticker, "5y")
    vol = df["Volume"] if df["Volume"].tail(60).sum() > 0 else (
        get_history(VOL_PROXY[ticker], "5y")["Volume"] if ticker in VOL_PROXY else None)
    if vol is None:
        return None
    _, per, info = MH.market_condition_history(df, vol)
    return dict(state=info["state"], since=per.iloc[-1]["start"], dist=info["dist_count"],
                through=info["last_date"], info=info)


def _safe_four_state(ticker):
    try:
        return four_state(ticker)
    except Exception:
        return None


@st.cache_data(ttl=900, show_spinner=False)
def cached_feed(url, name, days):
    return NF.rss_feed(url, name, days)


@st.cache_data(ttl=900, show_spinner=False)
def cached_groww():
    return NF.groww_news()


@st.cache_data(ttl=12 * 3600, show_spinner=False)
def fin_cached(ticker):
    return F.financial_tables(ticker)


@st.cache_data(ttl=900, show_spinner=False)
def news_cached(query, region, days):
    return NF.google_news(query, region, days)


@st.cache_data(ttl=12 * 3600, show_spinner=False)
def fund_cached(ticker):
    return F.get_fundamentals(ticker)


@st.cache_data(ttl=7 * 86400, show_spinner=False)
def name_search(name):
    """Last-resort company name -> NSE symbol lookup via Yahoo search (verify results)."""
    try:
        for q in yf.Search(name, max_results=5).quotes:
            sy = q.get("symbol", "")
            if sy.endswith(".NS"):
                return sy[:-3]
    except Exception:
        pass
    return None


@st.cache_data(ttl=12 * 3600, show_spinner=False)
def fetch_universe(name):
    if name == "Nifty 500":
        r = requests.get(NIFTY500_URL, headers=UA, timeout=20)
        r.raise_for_status()
        df = pd.read_csv(io.StringIO(r.text)).rename(columns={"Company Name": "Company"})
        return df[["Symbol", "Company", "Industry"]]

    def tables(url):
        r = requests.get(url, headers=UA, timeout=20)
        r.raise_for_status()
        return pd.read_html(io.StringIO(r.text))

    frames = []
    if "S&P 500" in name:
        t = tables(SP500_URL)[0]
        frames.append(pd.DataFrame({"Symbol": t["Symbol"], "Company": t["Security"],
                                    "Industry": t["GICS Sub-Industry"]}))
    if "Nasdaq-100" in name:
        t = next(x for x in tables(NDX_URL) if "Ticker" in x.columns and "Company" in x.columns)
        ind = t["GICS Sub-Industry"] if "GICS Sub-Industry" in t else (
            t["GICS Sector"] if "GICS Sector" in t else "-")
        frames.append(pd.DataFrame({"Symbol": t["Ticker"], "Company": t["Company"], "Industry": ind}))
    df = pd.concat(frames).drop_duplicates("Symbol")
    df["Symbol"] = df["Symbol"].astype(str).str.strip().str.replace(".", "-", regex=False)  # BRK.B -> BRK-B
    return df


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def build_dataset(symbols: tuple, industries: tuple, suffix: str, bench: str, div: float):
    bench_close = get_history(bench)["Close"]
    ind = dict(zip(symbols, industries))
    tick2sym = {s + suffix: s for s in symbols}
    tickers = list(tick2sym)
    rows = []
    for i in range(0, len(tickers), 100):
        chunk = tickers[i:i + 100]
        raw = yf.download(chunk, period="2y", auto_adjust=True, group_by="ticker",
                          threads=True, progress=False)
        for t in chunk:
            try:
                d = raw[t] if len(chunk) > 1 else raw
                d = E.flatten(d.copy()).dropna(subset=["Close"])
                r = E.analyze(tick2sym[t], d, bench_close, div)
                if r:
                    r["industry"] = ind.get(tick2sym[t], "-")
                    rows.append(r)
            except Exception:
                continue
    return E.add_ranks(pd.DataFrame(rows)) if rows else pd.DataFrame()


# ----------------------------- SIDEBAR ------------------------------
st.sidebar.title("📈 India Stock Lab")
if "page" not in st.session_state:
    st.session_state["page"] = "Global Overview" if db["settings"].get("seen_start") else "Start Here"
    db["settings"]["seen_start"] = True
    db_save()
st.sidebar.markdown(
    '<div class="brand"><div class="logo">📈</div><div><div class="name">India Stock Lab</div>'
    '<div class="tag">Find strong stocks. Trade only when the market agrees.</div></div></div>', unsafe_allow_html=True)
# US is macro-only (Market Direction / Global Overview); research & execution are India (NSE) only.
market = INDIA_MARKET
mk = MARKETS[market]
st.sidebar.caption("Macro: US -> India (NSE)  |  Research & Trading: India (NSE) only")
cur, unit = mk["cur"], mk["unit"]
nav_box = st.sidebar.container()
settings = st.sidebar.expander("⚙️ Settings: money, risk and data", expanded=False)
universe_name = (settings.selectbox("Universe to scan", mk["universes"])
                 if len(mk["universes"]) > 1 else mk["universes"][0])
total_equity = settings.number_input(
    f"Total portfolio equity ({cur})", mk["cap_min"], 10_000_000_000, mk["capital"], step=mk["cap_step"],
    key=f"cap_{market}")
sleeve_pct = settings.slider("Active sleeve (% of equity)", 10, 60, 35, 5)
buffer_pct = settings.slider("Cash buffer inside the sleeve (%)", 0, 50, 30, 5)
pos_cap_pct = settings.slider("Max position (% of sleeve)", 5, 25, 20)
regime_rule = "playbook" if settings.selectbox(
    "Market regime rule", ["Playbook: above a rising 50-DMA", "Strict: also above the 200-DMA"]
).startswith("Playbook") else "strict"
allow_pressure = settings.checkbox("Allow trading when the market is under pressure (half risk)", False)
override_lock = settings.checkbox("Override: unlock trading in research mode (not recommended)", False)
capital = total_equity
sleeve_cap = total_equity * sleeve_pct / 100
deployable = sleeve_cap * (1 - buffer_pct / 100)
pos_value_cap = sleeve_cap * pos_cap_pct / 100
settings.caption(f"Core {cur}{total_equity - sleeve_cap:,.0f} | sleeve {cur}{sleeve_cap:,.0f} | "
                   f"deployable {cur}{deployable:,.0f}")
base_risk = settings.slider("Risk per trade (%)", 0.25, 2.0, 1.0, 0.25)
max_stop = settings.slider("Max stop-loss (%)", 3.0, 12.0, 7.5, 0.5)
scan_size = settings.slider("Stocks to scan", 100, 500, 500, 50)
up = settings.file_uploader("Or upload your own universe (CSV: Symbol[, Industry])", type="csv")
if up is not None:
    st.session_state["uploaded_universe"] = pd.read_csv(up)
if settings.button("Refresh all data"):
    st.cache_data.clear()
    for k in [k for k in st.session_state if str(k).startswith("metrics::")]:
        st.session_state.pop(k)
    st.rerun()
st.sidebar.caption("Build 2026-12-18b")
st.sidebar.caption("Educational tool built on public methods. Not investment advice. "
                   "Free Yahoo data can be stale; verify on your broker chart. "
                   "Run after the close (NSE 3:30pm IST; US 4pm ET) for complete candles.")


MKEY = f"metrics::{market}::{universe_name}::{scan_size}"


def get_metrics():
    """Load (once per session) the scanned-universe metrics table."""
    if MKEY in st.session_state:
        return st.session_state[MKEY]
    upl = st.session_state.get("uploaded_universe")
    try:
        uni = upl.copy() if upl is not None else fetch_universe(universe_name)
    except Exception as e:
        st.error(f"Could not fetch the {universe_name} list ({e}). "
                 "Upload a CSV with a 'Symbol' column in the sidebar.")
        return None
    uni = uni.head(scan_size)
    if "Industry" not in uni:
        uni["Industry"] = "-"
    with st.spinner(f"Downloading and scoring {len(uni)} stocks (first run takes a few minutes)..."):
        m = build_dataset(tuple(uni["Symbol"].astype(str).str.strip()),
                          tuple(uni["Industry"].fillna("-")), mk["suffix"], mk["bench"], mk["div"])
    if m.empty:
        st.error("No data came back from Yahoo Finance. Try again in a few minutes.")
        return None
    st.session_state[MKEY] = m
    return m


# --------------------------- MARKET REGIME --------------------------
def index_regime(ticker):
    idx = get_history(ticker)
    vol = idx if idx["Volume"].tail(60).sum() > 0 else (
        get_history(VOL_PROXY[ticker]) if ticker in VOL_PROXY else None)
    return idx, vol, E.regime(idx, vol, base_risk, regime_rule)


data_error = None
bench_reg = dict(label="DOWNTREND (no data)", above50=False, above200=False, rising50=False, dist_count=None,
                 dist_dates=None, risk_pct=0.0)
try:
    # Always anchor trading regime & risk gate to India (Nifty 50), after reviewing US macro context.
    _, _, bench_reg = index_regime(MARKETS[INDIA_MARKET]["bench"])
except Exception as e:
    data_error = str(e) or type(e).__name__

try:
    ms = four_state(MARKETS[INDIA_MARKET]["bench"])
except Exception:
    ms = None
if ms:
    mstate, mstate_since = ms["state"], ms["since"].strftime("%d-%b-%Y")
    mstate_src = "four-state market direction rules (Market Direction History page)"
else:
    mstate = {"CONFIRMED UPTREND": MH.CONF, "UNDER PRESSURE": MH.PRESS}.get(bench_reg["label"], MH.CORR)
    mstate_since = "n/a"
    mstate_src = ("simple 50/200-DMA check, because no index volume was available for the four-state rules"
                  if not data_error else "fallback: market data could not be loaded, so the app stays in research mode")


def cap_for(state):
    if state == MH.CONF:
        return base_risk
    if (state == MH.PRESS and allow_pressure) or override_lock:
        return min(0.5, base_risk)
    return 0.0


trade_ok = mstate == MH.CONF or (mstate == MH.PRESS and allow_pressure)
unlocked = trade_ok or override_lock
risk_cap = cap_for(mstate)
use_risk = min(base_risk, risk_cap)
mode_txt = ("TRADING MODE" if trade_ok else
            ("RESEARCH MODE, trading unlocked by your override (half risk)" if override_lock else
             "RESEARCH MODE: no new trades, build your watch list"))
accent = MH.COLOR[mstate]
mode_short = "TRADING MODE" if trade_ok else "RESEARCH MODE"
st.markdown(f'<div class="banner" style="--accent:{accent}"><span class="pill">{mode_short}</span>'
            f'<span class="state">{MH.ICON[mstate]} {mk["bench_name"]}: {mstate}</span>'
            f'<span>since {mstate_since}</span><span>Risk cap <b>{risk_cap}%</b></span></div>', unsafe_allow_html=True)
st.caption(f"{mode_txt}. Status from the {mstate_src}.")


def pbl(label):
    return label if unlocked else "Save to watchlist for later"


def go_page(p):
    st.session_state["page"] = p


with nav_box:
    st.markdown(f'<div class="side-status" style="--accent:{accent}"><div class="s-title">{mk["bench_name"]}</div>'
                f'<div class="s-state">{MH.ICON[mstate]} {mstate}</div><div class="s-mode">{mode_short}</div></div>',
                unsafe_allow_html=True)
    for title, pgs in NAV:
        st.markdown(f'<div class="nav-title">{title.upper()}</div>', unsafe_allow_html=True)
        for p_ in pgs:
            locked = p_ in TRADING_ONLY and not unlocked
            lab_ = f"{UI.PAGE_ICON.get(p_, '•')}  {p_}"
            st.button(f"🔒  {p_}" if locked else lab_, key=f"nav_{p_}", width="stretch", disabled=locked,
                      type="primary" if st.session_state["page"] == p_ else "secondary",
                      on_click=go_page, args=(p_,),
                      help="Locked until the market is in a confirmed uptrend." if locked else None)
        if title.startswith("Trading") and not unlocked:
            st.caption("Playbook is locked. Positions stays open for exits and risk review only.")
page = st.session_state["page"]


def hdr(title):
    st.header(title)
    intro = UI.PAGE_INTRO.get(page)
    if intro:
        st.markdown(f'<div class="intro">{intro}</div>', unsafe_allow_html=True)


def show_df(df, **kw):
    cfg = {c: st.column_config.Column(help=UI.COLUMN_TIPS[c]) for c in df.columns if c in UI.COLUMN_TIPS}
    cfg.update(kw.pop("column_config", None) or {})
    return st.dataframe(df, column_config=cfg or None, **kw)


if page in TRADING_ONLY and not unlocked:
    hdr(f"{page} is locked")
    st.error(f"{mk['bench_name']} is **{mstate}**, so new trades are switched off. Use this time to research and be ready.")
    st.markdown("- **News & Buzz** and **Research**: find stocks in the news and build the watch list\n"
                "- **RS Leaders**, **Industry Groups**, **CANSLIM Screen**, **Base Patterns**: spot leaders and bases that are forming\n"
                "- **Manual Analysis** & **Watchlist**: review single-line news events, then route to Watchlist / BUY / SELL\n"
                "- **Positions**: review stops and exits on anything you already hold")
    st.stop()
DATA_FREE = {"Start Here", "Favorite Links", "Acronyms & Terms", "Saved Data", "Manual Analysis"}
if data_error:
    st.warning(f"Could not load {mk['bench_name']} data from Yahoo Finance ({data_error[:160]}). The app is in research mode "
               "until data loads. Favorite Links, Acronyms & Terms, Saved Data and Start Here still work.")
    if page not in DATA_FREE:
        st.error("This page needs market data. Press Try again, or wait a minute: Yahoo Finance sometimes limits requests.")
        st.button("Try again", key="retry_data", on_click=lambda: st.cache_data.clear())
        st.stop()


# ------------------------------ PAGES -------------------------------
def candle_chart(df, title, rs_line=None, dist_dates=None):
    rows = 3 if rs_line is not None else 2
    heights = [0.6, 0.2, 0.2] if rows == 3 else [0.75, 0.25]
    fig = make_subplots(rows=rows, cols=1, shared_xaxes=True, vertical_spacing=0.03, row_heights=heights)
    fig.add_trace(go.Candlestick(x=df.index, open=df["Open"], high=df["High"], low=df["Low"],
                                 close=df["Close"], name="Price"), row=1, col=1)
    for n_, col in ((50, "#f59e0b"), (200, "#3b82f6")):
        fig.add_trace(go.Scatter(x=df.index, y=df["Close"].rolling(n_).mean(), name=f"{n_} SMA",
                                 line=dict(width=1.3, color=col)), row=1, col=1)
    if dist_dates:
        pts = df.loc[df.index.isin(dist_dates)]
        fig.add_trace(go.Scatter(x=pts.index, y=pts["High"] * 1.01, mode="markers", name="Distribution day",
                                 marker=dict(symbol="triangle-down", size=10, color="red")), row=1, col=1)
    colors = np.where(df["Close"] >= df["Open"], "#16a34a", "#dc2626")
    fig.add_trace(go.Bar(x=df.index, y=df["Volume"], marker_color=colors, name="Volume"), row=2, col=1)
    if rs_line is not None:
        fig.add_trace(go.Scatter(x=rs_line.index, y=rs_line, name=f"RS line vs {mk['bench_name']}",
                                 line=dict(color="#8b5cf6")), row=3, col=1)
    fig.update_layout(title=title, height=720, xaxis_rangeslider_visible=False,
                      margin=dict(l=10, r=10, t=50, b=10), legend=dict(orientation="h"))
    return fig


STATUS_ICON = {"CONFIRMED UPTREND": "🟢", "UNDER PRESSURE": "🟠"}
STATUS_COLOR = {"CONFIRMED UPTREND": "#16a34a", "UNDER PRESSURE": "#f59e0b"}


def index_summary(name, ticker):
    idx, vol, reg = index_regime(ticker)
    c = idx["Close"]

    def chg(n):
        return (c.iloc[-1] / c.iloc[-1 - n] - 1) * 100 if len(c) > n else np.nan
    return dict(name=name, ticker=ticker, idx=idx, reg=reg, ms=_safe_four_state(ticker), close=float(c.iloc[-1]),
                d1=chg(1), m1=chg(21), m3=chg(63),
                off_high=(1 - c.iloc[-1] / c.tail(252).max()) * 100,
                ftd=E.follow_through(idx), no_vol=vol is None)


def x_status(x):
    ms_ = x.get("ms")
    if ms_:
        return ms_["state"], MH.ICON[ms_["state"]].split()[0], MH.COLOR[ms_["state"]], ms_["since"].strftime("%d-%b-%Y")
    lab = x["reg"]["label"]
    return lab, STATUS_ICON.get(lab, "🔴"), STATUS_COLOR.get(lab, "#dc2626"), None


def sparkline(idx, colour):
    d = idx.tail(150)
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=d.index, y=d["Close"], line=dict(color=colour, width=2), showlegend=False))
    fig.add_trace(go.Scatter(x=d.index, y=idx["Close"].rolling(50).mean().tail(150),
                             line=dict(color="#9ca3af", width=1, dash="dot"), showlegend=False))
    fig.update_layout(height=140, margin=dict(l=0, r=0, t=0, b=0),
                      xaxis=dict(visible=False), yaxis=dict(visible=False))
    return fig


# ---------------------- shared helpers for research pages ----------------------
def news_sources():
    reg = REGION[market]
    return list(NEWS_GROUPS[reg]) + [PUBLISHER_LABEL[reg]] + ([GROWW_LABEL] if reg == "IN" else [])


def run_buzz(days, chosen, extra="", resolve_other=False):
    reg = REGION[market]
    items, status = [], []

    def add(label, got=None, note=None):
        status.append(dict(source=label, items=len(got) if got else 0, note=note or "ok"))
        if got:
            items.extend(got)
    for label, queries in NEWS_GROUPS[reg].items():
        if label in chosen:
            got, errs = [], []
            for q in queries:
                try:
                    got += NF.google_news(q, reg, days)
                except Exception as e:
                    errs.append(f"'{q}': {type(e).__name__}")
            add(label, got, "; ".join(errs[:2]) if errs else None)
    if extra:
        try:
            add("Google News: extra search", NF.google_news(extra, reg, days))
        except Exception as e:
            add("Google News: extra search", None, type(e).__name__)
    if PUBLISHER_LABEL[reg] in chosen:
        for name, url in NF.RSS_FEEDS[reg].items():
            try:
                add(name, cached_feed(url, name, days))
            except Exception as e:
                add(name, None, f"{type(e).__name__}: {str(e)[:70]}")
    groww_items = []
    if reg == "IN" and GROWW_LABEL in chosen:
        try:
            groww_items = [x for x in cached_groww() if x.get("age_days") is None or x["age_days"] <= days]
            add(GROWW_LABEL, groww_items, None if groww_items else "page read, but no items found (its layout may have changed)")
        except Exception as e:
            add(GROWW_LABEL, None, f"{type(e).__name__}: {str(e)[:70]}")
    try:
        uni = st.session_state.get("uploaded_universe")
        uni = uni if (uni is not None and "Company" in uni) else fetch_universe(universe_name)
    except Exception as e:
        uni = None
        status.append(dict(source="Company list", items=0, note=f"could not load for name matching ({e})"))
    if groww_items and uni is not None:
        lut, looked = NF.build_names(uni), 0
        for it in groww_items:
            sym = lut.get(NF.norm(it.get("company", "")))
            if not sym and resolve_other and looked < 30:
                looked += 1
                sym = name_search(it["company"])
            if sym:
                it["symbols"] = [sym]
    agg = NF.aggregate(items, uni, reg)
    return dict(n_items=len(items), status=pd.DataFrame(status), agg=agg, when=dt.datetime.now().strftime("%d %b %H:%M"))


def fund_eval(sym):
    return F.evaluate(fund_cached(sym + mk["suffix"]), mk["min_mcap"], mk["mcap_div"])


def metrics_rows(symbols):
    mm = st.session_state.get(MKEY)
    bench = get_history(mk["bench"])["Close"]
    rows = []
    for s in symbols:
        if mm is not None and s in set(mm["symbol"]):
            rows.append(mm[mm["symbol"] == s].iloc[0].to_dict())
            continue
        try:
            r = E.analyze(s, get_history(s + mk["suffix"]), bench, mk["div"])
            if r:
                r["industry"] = "-"
                rows.append(r)
        except Exception:
            pass
    out = pd.DataFrame(rows)
    if len(out) and "rs_rating" not in out:
        out["rs_rating"] = np.nan
    return out


POOL_CATS = ["CANSLIM", "PEAD", "Big orders", "Demerger"]
POOL_TO_CATALYST = {"CANSLIM": "CANSLIM", "PEAD": "PEAD", "Big orders": "Bulk / block deal", "Demerger": "Demerger / spin-off"}


def _g(v, nd=0):
    return None if v is None else round(v, nd) if nd else round(v)


def strat_canslim(base, vol_x, max_fund, mcap_ok):
    rows = []
    cand = base[(base["trig1"] | base["trig2"]) & base["uptrend"] & (base["off_high"] <= 15)
                & (base["rvol21"] >= vol_x)].sort_values("rs_rating", ascending=False).head(max_fund)
    for _, r in cand.iterrows():
        ev = fund_eval(r["symbol"])
        if ev["result"] == "FAIL" or not mcap_ok(ev):
            continue
        rows.append({"symbol": r["symbol"], "industry": r["industry"], "close": r["close"], "1D %": r["chg_1d"],
                     "RS": r["rs_rating"], "Vol x 1M": r["rvol21"], "CLV": r["clv"],
                     "trigger": "Breakout" if r["trig1"] else "Absorption", "off high %": r["off_high"],
                     "EPS YoY %": _g(ev["eps_pct"]), "Sales YoY %": _g(ev["sales_pct"]), "ROE %": _g(ev["roe"], 1),
                     "Mcap": _g(ev["mcap_u"]), "CANSLIM (Yahoo)": ev["result"]})
    return pd.DataFrame(rows)


def strat_pead(base, vol_x, max_fund, mcap_ok):
    rows = []
    cand = base[base["pead_gap"].notna() & base["pead_held"] & (base["rvol21"] >= vol_x)
                & base["above50"]].sort_values("rs_rating", ascending=False).head(max_fund)
    for _, r in cand.iterrows():
        ev = fund_eval(r["symbol"])
        if not mcap_ok(ev):
            continue
        rows.append({"symbol": r["symbol"], "industry": r["industry"], "close": r["close"], "RS": r["rs_rating"],
                     "gap %": r["pead_gap"], "days since gap": r["pead_days"], "Vol x 1M": r["rvol21"],
                     "EPS YoY %": _g(ev["eps_pct"]),
                     "earnings growth >= 25%": "✅" if ev["tests"]["eps"] else ("—" if ev["tests"]["eps"] is None else "❌"),
                     "Mcap": _g(ev["mcap_u"])})
    return pd.DataFrame(rows)


def strat_big_orders(bulk_f, block_f, use_news, vol_x, pmin, pmax, mcap_ok):
    rows, src = [], {}
    for kind, f_ in (("Bulk", bulk_f), ("Block", block_f)):
        if f_ is None:
            continue
        try:
            summ = D.summarize(D.read_deals(f_, f_.name))
        except Exception as e:
            st.error(f"Could not read the {kind.lower()} deals file ({e})")
            continue
        for _, d_ in summ.iterrows():
            sym_ = d_["symbol"]
            if kind == "Block":
                val = d_["value"] / 1e7
                if val >= 25:
                    src.setdefault(sym_, []).append(f"Block buy ₹{val:,.0f} Cr")
            else:
                try:
                    pct = d_["qty"] / float(yf.Ticker(sym_ + mk["suffix"]).fast_info["shares"]) * 100
                except Exception:
                    pct = None
                if pct is not None and pct > 0.5:
                    src.setdefault(sym_, []).append(f"Bulk buy {pct:.2f}% of equity")
    if use_news:
        nb = st.session_state.get(f"buzz_{market}")
        if nb is None:
            nb = run_buzz(3, [l_ for l_ in news_sources() if l_.startswith("Google")], "")
            st.session_state[f"buzz_{market}"] = nb
        if not nb["agg"].empty:
            for s_ in nb["agg"][nb["agg"]["order_win"]]["symbol"]:
                src.setdefault(s_, []).append("Order-win headline")
    mt = metrics_rows(list(src))
    if len(mt):
        mt = mt[(mt["rvol21"] >= vol_x) & mt["above50"] & (mt["close"] >= pmin) & (mt["close"] <= pmax)]
    for _, r in mt.iterrows():
        ev = fund_eval(r["symbol"])
        if not mcap_ok(ev):
            continue
        rows.append({"symbol": r["symbol"], "close": r["close"], "1D %": r["chg_1d"], "Vol x 1M": r["rvol21"],
                     "off high %": r["off_high"], "order signal": "; ".join(src[r["symbol"]]), "Mcap": _g(ev["mcap_u"])})
    return pd.DataFrame(rows)


def strat_demerger(dem_text, vol_x, min_mcap=500):
    rows = []
    for s_ in [x.strip().upper().replace(mk["suffix"], "") for x in dem_text.replace(" ", ",").split(",") if x.strip()]:
        try:
            dfd = get_history(s_ + mk["suffix"])
            if len(dfd) < 70:
                rows.append({"symbol": s_, "status": f"Only {len(dfd)} sessions of history"})
                continue
            sc = E.playbook_scan(dfd, mk["div"])
            ev = fund_eval(s_)
            if ev["mcap_u"] is not None and ev["mcap_u"] <= min_mcap:
                continue
            stt, _ = E.playbook_verdict(sc, mk["min_to"], False, "Demerger / spin-off", risk_cap)
            t_ = sc["today"]
            rows.append({"symbol": s_, "sessions listed": len(dfd), "under 1 year": "✅" if len(dfd) < 252 else "❌",
                         "close": round(sc["close"], 2), "Vol x 50D": round(t_["rvol"], 1), "CLV": round(t_["clv"], 2),
                         "volume ok": "✅" if t_["rvol"] >= vol_x else "—", "Mcap": _g(ev["mcap_u"]), "status": stt})
        except Exception as e:
            rows.append({"symbol": s_, "status": f"No data ({type(e).__name__})"})
    return pd.DataFrame(rows)


def build_pool(m, cats, min_rs, vol_x, max_fund, cmin, cmax, bulk_f, block_f, use_news, dem_text, canslim_set):
    base = m[(m["rs_rating"] >= min_rs) & (m["turnover"] >= mk["min_to"])]

    def mcap_ok(ev):
        return ev["mcap_u"] is None or (cmin <= ev["mcap_u"] <= cmax)
    tags = {}

    def tag(sym, cat, detail):
        t = tags.setdefault(sym, dict(cats=[], det=[]))
        if cat not in t["cats"]:
            t["cats"].append(cat)
        t["det"].append(f"{cat}: {detail}")
    if "CANSLIM" in cats:
        for _, r in strat_canslim(base, vol_x, max_fund, mcap_ok).iterrows():
            tag(r["symbol"], "CANSLIM", f"{r['trigger']} on {r['Vol x 1M']}x volume, EPS {r['EPS YoY %']}%, "
                                          f"sales {r['Sales YoY %']}%, ROE {r['ROE %']}% ({r['CANSLIM (Yahoo)']})")
        cs_ = st.session_state.get(f"cs::{MKEY}")
        if cs_ is not None and len(cs_):
            for s_ in cs_[cs_["Result"] == "PASS"]["Symbol"]:
                tag(s_, "CANSLIM", "passed the CANSLIM Screen page")
        for s_ in sorted(canslim_set):
            tag(s_, "CANSLIM", "on your Screener.in list")
    if "PEAD" in cats:
        for _, r in strat_pead(base, vol_x, max_fund, mcap_ok).iterrows():
            tag(r["symbol"], "PEAD", f"gap up {r['gap %']}% {r['days since gap']} sessions ago, still holding, "
                                       f"volume {r['Vol x 1M']}x, EPS {r['EPS YoY %']}%")
    if "Big orders" in cats:
        for _, r in strat_big_orders(bulk_f, block_f, use_news, vol_x, 0.0, 1e9, mcap_ok).iterrows():
            tag(r["symbol"], "Big orders", f"{r['order signal']}, volume {r['Vol x 1M']}x")
    if "Demerger" in cats and dem_text.strip():
        for _, r in strat_demerger(dem_text, vol_x).iterrows():
            if "close" in r and pd.notna(r.get("close")):
                tag(r["symbol"], "Demerger", f"{r['sessions listed']} sessions listed, volume {r['Vol x 50D']}x, "
                                               f"market cap {r['Mcap']}")
    if not tags:
        return pd.DataFrame()
    mt = metrics_rows(list(tags))
    mtd = {r["symbol"]: r for _, r in mt.iterrows()} if len(mt) else {}
    mm = st.session_state.get(MKEY)
    rows = []
    for sym, t in tags.items():
        try:
            df = get_history(sym + mk["suffix"])
            sc = E.playbook_scan(df, mk["div"]) if len(df) >= 70 else None
            ev = fund_eval(sym)
            primary = POOL_TO_CATALYST[t["cats"][0]]
            status = E.playbook_verdict(sc, mk["min_to"], False, primary, risk_cap)[0] if sc else "Short history"
            r = mtd.get(sym)
            rs = r["rs_rating"] if r is not None and "rs_rating" in r else np.nan
            if mm is not None and sym in set(mm["symbol"]):
                rs = mm[mm["symbol"] == sym].iloc[0]["rs_rating"]
            c = df["Close"]
            rows.append({"symbol": sym, "Catalysts": ", ".join(t["cats"]), "Status": status,
                         "Close": round(float(c.iloc[-1]), 2), "1D %": round(float(c.iloc[-1] / c.iloc[-2] - 1) * 100, 2),
                         "RS": rs, "Vol x 50D": round(sc["today"]["rvol"], 1) if sc else np.nan,
                         "Pivot": round(sc["pivot"], 2) if sc else np.nan,
                         "vs pivot %": round(sc["ext_pct"], 1) if sc else np.nan,
                         "Mcap": _g(ev["mcap_u"]), "Evidence": " || ".join(t["det"])})
        except Exception:
            continue
    out = pd.DataFrame(rows)
    if out.empty:
        return out
    rank = out["Status"].map(lambda s: 0 if s.startswith("ENTRY") else 1 if s.startswith("TECHNICAL") else
                             2 if s.startswith("SETUP") else 3 if s.startswith(("WATCH", "EXTENDED")) else 4)
    out["_n"] = out["Catalysts"].str.count(",") + 1
    out["_r"] = rank
    return out.sort_values(["_n", "_r", "RS"], ascending=[False, True, False]).drop(columns=["_n", "_r"]).reset_index(drop=True)


def watch_status(sym):
    try:
        df = get_history(sym + mk["suffix"])
        c = df["Close"]
        row = {"Close": round(float(c.iloc[-1]), 2), "1D %": round(float(c.iloc[-1] / c.iloc[-2] - 1) * 100, 2),
               "3M %": round(float(c.iloc[-1] / c.iloc[-64] - 1) * 100, 1) if len(c) > 64 else None,
               "Above 50-DMA": bool(c.iloc[-1] > c.rolling(50).mean().iloc[-1])}
        if len(df) >= 70:
            sc = E.playbook_scan(df, mk["div"])
            row["Playbook status"] = E.playbook_verdict(sc, mk["min_to"], False, "None", risk_cap)[0]
            row["Pivot"] = round(sc["pivot"], 2)
        return row
    except Exception as e:
        return {"Playbook status": f"No data ({type(e).__name__})"}


def quick_row(sym):
    st_ = watch_status(sym)
    try:
        ev = fund_eval(sym)
        canslim = ev["result"]
    except Exception:
        canslim = "n/a"
    return {"Symbol": sym, **st_, "CANSLIM (Yahoo)": canslim}


def send_to_playbook(syms):
    if unlocked:
        st.session_state.update({f"pbs_{market}": ", ".join(syms), "page": "Playbook"})
    else:
        for s_ in syms:
            ST.add_watch(db, market, s_)
        db_save()
        st.session_state["page"] = "Watchlist"


def show_results(df, key):
    show_df(df, width="stretch", hide_index=True)
    syms = df["symbol"].tolist()
    c1, c2 = st.columns([3, 1])
    pick = c1.multiselect("Add to watchlist", syms, key=f"wl_pick_{key}")
    if c2.button("Add", key=f"wl_add_{key}", disabled=not pick):
        n = sum(ST.add_watch(db, market, s) for s in pick)
        db_save()
        st.toast(f"Added {n} to the watchlist")
    st.button(pbl("Analyze these in the Playbook"), key=f"pb_{key}", on_click=send_to_playbook, args=(syms[:20],))


def render_index_cards(mkname, sums):
    cols = st.columns(len(sums))
    for col, x in zip(cols, sums):
        reg = x["reg"]
        with col:
            lab_, icon_, colr_, since_ = x_status(x)
            st.markdown(f"#### {icon_} {x['name']}")
            st.metric("Close", f"{x['close']:,.0f}", f"{x['d1']:+.2f}% today")
            st.plotly_chart(sparkline(x["idx"], colr_),
                            width="stretch", key=f"spark_{mkname}_{x['ticker']}")
            st.caption(f"**{lab_}**" + (f" since {since_}" if since_ else ""))
            st.caption(f"50 SMA {reg['sma50']:,.0f} ({'above' if reg['above50'] else 'below'}"
                       f"{', rising' if reg.get('rising50') else ', not rising'}) | "
                       f"200 SMA {reg['sma200']:,.0f} ({'above' if reg['above200'] else 'below'})")
            dd = reg["dist_count"]
            st.caption(f"Distribution days (25): {dd if dd is not None else 'n/a'}")
            st.caption(f"Follow-through: {x['ftd']}")
    tbl = pd.DataFrame([{
        "Index": x["name"], "Status": f"{x_status(x)[1]} {x_status(x)[0]}" + (f" (since {x_status(x)[3]})" if x_status(x)[3] else ""),
        "Close": round(x["close"], 1), "1D %": round(x["d1"], 2), "1M %": round(x["m1"], 1),
        "3M %": round(x["m3"], 1), "Off 52-wk high %": round(x["off_high"], 1),
        "vs 50 SMA": "Above" if x["reg"]["above50"] else "Below",
        "vs 200 SMA": "Above" if x["reg"]["above200"] else "Below",
        "Dist. days (25)": x["reg"]["dist_count"] if x["reg"]["dist_count"] is not None else "n/a",
        "Risk cap %": cap_for(x_status(x)[0])} for x in sums])
    show_df(tbl, width="stretch", hide_index=True)


if page == "Global Overview":
    hdr("Global Market Overview")
    allsums = {}
    for mkname, cfg in MARKETS.items():
        ss = []
        for nm, tk in cfg["indices"].items():
            try:
                ss.append(index_summary(nm, tk))
            except Exception as e:
                st.warning(f"Could not load {nm} ({tk}): {e}")
        allsums[mkname] = ss
    parts = []
    for mkname, ss in allsums.items():
        b = next((x for x in ss if x["ticker"] == MARKETS[mkname]["bench"]), None)
        if b:
            lab_, icon_, _, since_ = x_status(b)
            parts.append(f"**{mkname.split(' (')[0]}** ({MARKETS[mkname]['bench_name']}): {icon_} {lab_}"
                         f" - {'TRADING MODE' if lab_ == MH.CONF or (lab_ == MH.PRESS and allow_pressure) else 'RESEARCH MODE'}")
    st.markdown("  |  ".join(parts))
    st.caption("Status uses the four-state market direction rules (see Market Direction History). New trades are allowed "
               "only in a confirmed uptrend; in any other state the app is in research mode.")
    for mkname, ss in allsums.items():
        if ss:
            st.subheader("🇮🇳 India (NSE / BSE)" if mkname.startswith("India") else "🇺🇸 United States (NYSE / Nasdaq)")
            render_index_cards(mkname, ss)
    st.caption("Distribution days use index volume, or a tracking ETF when Yahoo has none (BSE Sensex uses the Nifty 50 "
               "ETF as a rough proxy). Open 'Market Direction' for full charts and breadth.")
    changed = False
    for mkname, ss in allsums.items():
        rows = [dict(index=x["name"], status=x["reg"]["label"], close=round(x["close"], 1),
                     dist_days=x["reg"]["dist_count"]) for x in ss]
        if rows:
            changed |= ST.log_regime(db, mkname, rows)
    if changed:
        db_save()

elif page == "Start Here":
    hdr("Welcome to India Stock Lab")
    c1, c2, c3 = st.columns(3)
    for col, (n, t, b) in zip((c1, c2, c3), [
            ("1", "Check the market", "Open <b>Global Overview</b>. Green (a confirmed uptrend) means conditions favour buying. "
                                      "Anything else means research only. Most stocks follow the market, so this always comes first."),
            ("2", "Follow the mode", "<b>Trading mode</b> unlocks the Playbook. <b>Research mode</b> locks it: you prepare "
                                     "instead, with news, a watch list and the Research Checklist."),
            ("3", "Do the work", "<b>Find ideas:</b> News &amp; Buzz, Research, RS Leaders. <b>Plan:</b> Playbook (entry, stop-loss, exits). "
                                 "<b>Track:</b> Positions and Watchlist.")]):
        col.markdown(f'<div class="card"><div class="num">{n}</div><h4>{t}</h4><div>{b}</div></div>', unsafe_allow_html=True)
    st.subheader("Where the markets stand today")
    m1, m2 = st.columns(2)
    for col, (mkname, cfg) in zip((m1, m2), MARKETS.items()):
        ms_ = _safe_four_state(cfg["bench"])
        if ms_:
            col.metric(f"{cfg['bench_name']} ({mkname.split(' (')[0]})", f"{MH.ICON[ms_['state']]} {ms_['state']}",
                       f"since {ms_['since'].strftime('%d-%b-%Y')}", delta_color="off",
                       help="The market's four-state condition. Only 'Confirmed Uptrend' allows new trades.")
        else:
            col.metric(f"{cfg['bench_name']}", "No data", help="Index data could not be loaded.")
    b1, b2, b3 = st.columns(3)
    b1.button("Open the Global Overview", on_click=go_page, args=("Global Overview",), type="primary")
    b2.button("Open the Research Checklist", on_click=go_page, args=("Research Checklist",))
    b3.button("Look up an acronym", on_click=go_page, args=("Acronyms & Terms",))
    st.subheader("The four market conditions")
    st.markdown("""
| Condition | In plain words | What to do |
| :--- | :--- | :--- |
| 🟢 **Confirmed uptrend** | The market is rising and big investors are not selling much | Trading mode. Buy strong stocks breaking out of tight patterns, starting small |
| 🟤 **Uptrend under pressure** | Selling is building up; the rise may be tiring | Be very selective, set a sell price for every holding, take profits at +20-25% |
| ⚪ **Rally attempt** | The market fell, hit a low and is trying to recover | No new buys. Wait for a follow-through day (a strong up day on higher volume) |
| 🔴 **Market in correction** | Most stocks are falling | No new buys. Protect money, raise cash, build your watch list |
""")
    st.subheader("Five rules this app is built on")
    st.markdown("""
1. **Trade with the market.** Roughly three in four stocks move with the index.
2. **Buy strength, not bargains.** Favour stocks with high RS (Relative Strength) breaking out on heavy volume.
3. **Always know your exit.** Every plan has a stop-loss of at most 7.5-10% and clear profit rules.
4. **Risk a small slice.** About 0.5-1.5% of your total money per trade, and keep a cash buffer.
5. **Keep the long-term core.** Active trading is a smaller sleeve (30-40%); the rest is steady investing.
""")
    st.caption("New to the jargon? Hover over any label with a (?) for a plain-English tip, or open Acronyms & Terms. "
               "This app is an educational tool, not investment advice.")

elif page == "Research Checklist":
    hdr(f"Research Checklist: {market}")
    ms_ = _safe_four_state(mk["bench"])
    info = ms_["info"] if ms_ else None
    left, right = st.columns([3, 2])
    items_by_state = {
        MH.CORR: ["No new buys today",
                  "Check every holding against its stop-loss (Positions page)",
                  "Sell the weakest holdings and cut losses at your stop",
                  "Raise cash towards the top of your buffer. No borrowing (margin)",
                  "Add 3-5 strong stocks to the Watchlist (high RS, holding above the 50-day average)",
                  "Write the pivot (buy point), trigger and stop for each watch-list stock",
                  "Keep your monthly SIP going into the long-term core"],
        MH.RA: ["No new buys until a follow-through day",
                "Keep stops on holdings and do not add to them",
                "Check whether the low has been undercut (the attempt fails if it has)",
                "Refresh the Watchlist and its pivots",
                "Run News & Buzz for leaders with fresh news",
                "Decide the first purchase only (40% tranche) for when the market confirms"],
        MH.PRESS: ["Buy only exceptional stocks and in small size",
                   "Set a defensive sell price for every holding",
                   "Take profits in the +20-25% zone",
                   "Keep the cash buffer intact",
                   "Prepare for a possible correction: list which holdings you would sell first"],
        MH.CONF: ["Market is in a confirmed uptrend: use Research, then the Playbook",
                  "Build the pool and read each stock's chart",
                  "Enter in three tranches, with a stop-loss on every position",
                  "Review exits on Positions every day",
                  "Keep the cash buffer and the position size limits"]}
    items = items_by_state[mstate]
    with right:
        st.markdown("#### Market tracker")
        st.metric("Condition", f"{MH.ICON[mstate]} {mstate}", f"since {mstate_since}", delta_color="off")
        if info and mstate in (MH.CORR, MH.RA):
            sl = info["sessions_since_low"]
            t1, t2 = st.columns(2)
            t1.metric("Sessions since the low", sl, help="Trading days since the latest low. The count restarts if the low is undercut.")
            t2.metric("Low price", f"{info['low_price']:,.0f}", help="If the index trades below this, the rally attempt fails.")
            st.caption(f"Low set on {info['low_date'].strftime('%d-%b-%Y')}.")
            if mstate == MH.CORR:
                need = max(0, info["ra_sessions"] - sl)
                st.info(f"**Next step:** a rally attempt begins on the first up-day at least {info['ra_sessions']} sessions after the low "
                        f"day ({need} more session(s) needed). Trading below {info['low_price']:,.0f} restarts the count.")
            else:
                wait = max(0, info["ftd_min"] - sl)
                ok_today = info["last_chg"] >= info["ftd_gain"] and info["vol_up"]
                st.info(f"**Next step:** a follow-through day confirms the uptrend: a gain of {info['ftd_gain']}% or more on volume above the "
                        f"previous day, from day 4 of the attempt ({wait} more session(s) before one can count).")
                st.write(f"Latest session: {info['last_chg']:+.2f}% on {'higher' if info['vol_up'] else 'lower'} volume. "
                         + ("✅ This would count as a follow-through day." if ok_today and wait == 0 else "Not a follow-through day yet."))
                st.warning(f"The attempt fails if the index trades below {info['low_price']:,.0f}.")
        elif info and mstate in (MH.CONF, MH.PRESS):
            st.metric("Distribution days (this uptrend)", info["dist_count"],
                      help="Days of heavy selling since this uptrend began.")
            st.caption(f"Under pressure at {info['pressure_n']}, correction at {info['correction_n']}.")
        elif not info:
            st.caption("The four-state detail needs index volume. Open Market Direction History and upload the Investing.com file.")
    with left:
        st.markdown("#### Today's checklist")
        ck = db["settings"].setdefault("checklist", {}).setdefault(market, {})
        today_ = dt.date.today().isoformat()
        if ck.get("date") != today_ or ck.get("state") != mstate:
            ck.clear()
            ck.update(date=today_, state=mstate, done={})
        changed_ = False
        for i_, item_ in enumerate(items):
            v_ = st.checkbox(item_, value=ck["done"].get(str(i_), False), key=f"chk_{market}_{mstate}_{i_}")
            if v_ != ck["done"].get(str(i_), False):
                ck["done"][str(i_)] = v_
                changed_ = True
        if changed_:
            db_save()
        done_n = sum(ck["done"].values())
        st.progress(done_n / len(items), text=f"{done_n} of {len(items)} done today (resets each day)")
    st.markdown("---")
    st.subheader("Watch-list levels")
    wl_ = [w for w in db["watchlist"] if w["market"] == market]
    if not wl_:
        st.info("Your Watchlist is empty. Add strong stocks from News & Buzz, Research, RS Leaders or Stock Evaluation, "
                "then their buy points (pivots) appear here.")
        w1, w2 = st.columns(2)
        w1.button("Go to News & Buzz", on_click=go_page, args=("News & Buzz",))
        w2.button("Go to Research", on_click=go_page, args=("Research",))
    else:
        rows_ = []
        with st.spinner("Updating prices..."):
            for w in wl_:
                r_ = watch_status(w["symbol"])
                piv, cl = r_.get("Pivot"), r_.get("Close")
                rows_.append({"Symbol": w["symbol"], "Close": cl, "Pivot": piv,
                              "% to pivot": round((piv / cl - 1) * 100, 1) if piv and cl else None,
                              "Alert above": round(piv * 1.001, 2) if piv else None,
                              "Playbook status": r_.get("Playbook status", "n/a"), "Note": w.get("note", "")})
        wdf_ = pd.DataFrame(rows_).sort_values("% to pivot", key=lambda s_: s_.abs(), na_position="last")
        show_df(wdf_, width="stretch", hide_index=True,
                column_config={"% to pivot": st.column_config.NumberColumn(
                    "% to pivot", help="How far the price must rise to reach the pivot (buy point). Small = close to a buy signal."),
                    "Alert above": st.column_config.NumberColumn(
                        "Alert above", help="Set a price alert here. A close above it, on strong volume, is the breakout trigger.")})
        st.caption("Set price alerts at the 'Alert above' level in your broker app, so you are told when a stock reaches its buy point.")
    st.subheader("Your positions")
    npos_ = len([p for p in db["positions"] if p.get("market") == market and p.get("Symbol")])
    st.write(f"{npos_} position(s) recorded for this market." if npos_ else "No positions recorded for this market.")
    st.button("Review stops and exits on Positions", on_click=go_page, args=("Positions",))
    with st.expander("Why not buy now?"):
        st.markdown("Most stocks fall when the market falls, even good ones. Waiting costs little: strong stocks usually "
                    "break out in the first days and weeks of a new uptrend, and by then you will have your list and plans ready. "
                    "Preparation is the work of this phase.")

elif page == "Acronyms & Terms":
    hdr("Acronyms & Terms")
    gl_ = pd.DataFrame(UI.glossary_rows())
    g1, g2 = st.columns([2, 3])
    q_ = g1.text_input("Search (for example RS, DMA, pivot, SME)", key="gl_q")
    cats_ = g2.multiselect("Category", sorted(gl_["Category"].unique()), key="gl_cat")
    view_ = gl_
    if q_:
        view_ = view_[view_.apply(lambda r_: q_.lower() in " ".join(r_.astype(str)).lower(), axis=1)]
    if cats_:
        view_ = view_[view_["Category"].isin(cats_)]
    st.caption(f"{len(view_)} of {len(gl_)} terms")
    show_df(view_, width="stretch", hide_index=True, height=560)
    st.download_button("Download the glossary (CSV)", gl_.to_csv(index=False), "glossary.csv")

elif page == "Market Direction":
    hdr(f"Market Direction: {market}")
    name = st.selectbox("Index", list(mk["indices"]))
    ticker = mk["indices"][name]
    try:
        idx, vol, reg = index_regime(ticker)
    except Exception as e:
        st.error(f"Could not load {name} ({ticker}): {e}")
        st.stop()
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Close", f"{reg['close']:,.0f}")
    c2.metric("vs 50 SMA", "Above" if reg["above50"] else "Below")
    c2.caption(f"50 SMA: {reg['sma50']:,.0f}")
    c3.metric("vs 200 SMA", "Above" if reg["above200"] else "Below")
    c3.caption(f"200 SMA: {reg['sma200']:,.0f}")
    c4.metric("Distribution days (25)", reg["dist_count"] if reg["dist_count"] is not None else "n/a")
    st.info(f"**Status:** {reg['label']}  |  **Follow-through:** {E.follow_through(idx)}")
    try:
        _ms, _mp, _mi = MH.market_condition_history(idx, vol["Volume"] if vol is not None else None)
        st.caption(f"Four-state condition: {MH.ICON[_mp.iloc[-1]['state']]} **{_mp.iloc[-1]['state']}** since "
                   f"{_mp.iloc[-1]['start'].strftime('%d-%b-%Y')} (full table on the Market Direction History page)")
    except Exception:
        pass
    with st.expander("Notes: why market direction matters and how to act on it", expanded=False):
        st.markdown("""
**Why it matters.** A widely quoted finding behind the CANSLIM method is that roughly three out of four stocks move with the
general market. Trade in the direction of the trend, and be most selective when it is not supportive.

| Condition | Meaning | What to do |
| :--- | :--- | :--- |
| 🟢 Confirmed uptrend | A follow-through day has confirmed a new uptrend and distribution is light | Best time for new buys on proper breakouts. Build positions gradually and add only while the market and your stocks hold up |
| 🟤 Uptrend under pressure | Institutional selling is building and the uptrend may be tiring | Be very selective with new buys, favour only exceptional stocks, set a defensive sell price on every holding |
| ⚪ Rally attempt | A correction low is in and the index is trying to recover | No new buying yet. Wait for a follow-through day. The attempt fails if the low is undercut |
| 🔴 Correction | Most stocks follow the index lower | Avoid new buys, sell weak holdings and cut losses at 7-8%, raise cash, and use the time to build a watch list of strong stocks for the next uptrend |

**Signals tracked:** distribution days (heavy selling) and follow-through days (a strong rally on rising volume that confirms a
new uptrend). The exact rules and thresholds are on the Market Direction History page. Watch the major indexes, especially the
Nifty 50 for India and the Nasdaq and S&P 500 for the US.
""")
    if vol is None:
        st.warning("No usable volume for this index on Yahoo, so distribution days can't be counted.")
    elif vol is not idx:
        st.caption(f"Index volume unavailable on Yahoo; distribution days use {VOL_PROXY[ticker]} as a proxy.")
    st.plotly_chart(candle_chart(idx.tail(250), name, dist_dates=reg["dist_dates"]), width="stretch")

    st.subheader(f"Breadth ({universe_name} scan)")
    m = st.session_state.get(MKEY)
    if m is None and st.button("Load breadth data (scans the universe)"):
        m = get_metrics()
    if m is not None:
        b1, b2, b3, b4 = st.columns(4)
        b1.metric("Above 50 DMA", f"{m['above50'].mean()*100:.0f}%")
        b2.metric("Above 200 DMA", f"{m['above200'].mean()*100:.0f}%")
        b3.metric("52-wk highs", int(m["new_high"].sum()))
        b4.metric("52-wk lows", int(m["new_low"].sum()))
        st.caption(f"{len(m)} stocks scanned. Healthy markets show breadth expanding and highs outnumbering lows.")

elif page == "RS Leaders":
    hdr(f"Relative Strength Leaders: {market}")
    m = get_metrics()
    if m is not None:
        f1, f2, f3, f4 = st.columns(4)
        min_rs = f1.slider("Min RS rating", 1, 99, 80)
        min_to = f2.number_input(f"Min traded value ({cur} {unit})", 0.0, 5000.0, mk["min_to"])
        uptrend = f3.checkbox("Uptrend only (price > 50 SMA > 200 SMA)", True)
        rs_hi = f4.checkbox("RS line at 52-wk high", False)
        d = m[(m["rs_rating"] >= min_rs) & (m["turnover"] >= min_to)]
        if uptrend:
            d = d[d["uptrend"]]
        if rs_hi:
            d = d[d["rs_line_high"]]
        cols = ["symbol", "industry", "close", "chg_1d", "rs_rating", "acc_dist", "ret_3m", "ret_6m",
                "ret_12m", "off_high", "rs_line_high", "turnover", "pattern"]
        d = d.sort_values("rs_rating", ascending=False)[cols]
        st.caption(f"{len(d)} stocks match. RS rating = percentile rank of a weighted 3/6/9/12-month return "
                   f"across the scanned universe, benchmarked on {mk['bench_name']} for the RS line. "
                   "Acc/Dist grade = percentile of 13-week up vs down volume. "
                   f"'turnover' is 50-day average traded value in {cur} {unit}.")
        show_df(d, width="stretch", hide_index=True)
        st.download_button("Download CSV", d.to_csv(index=False), "rs_leaders.csv")

elif page == "Base Patterns":
    hdr(f"Base Pattern Scanner: {market}")
    m = get_metrics()
    if m is not None:
        f1, f2, f3 = st.columns(3)
        kinds = f1.multiselect("Patterns", ["Cup with handle", "Double bottom", "Flat base", "VCP-like"],
                               default=["Cup with handle", "Flat base", "VCP-like", "Double bottom"])
        min_rs = f2.slider("Min RS rating", 1, 99, 70)
        min_to = f3.number_input(f"Min traded value ({cur} {unit})", 0.0, 5000.0, mk["min_to"])
        d = m[(m["pattern"].isin(kinds)) & (m["rs_rating"] >= min_rs) & (m["turnover"] >= min_to)].copy()
        if d.empty:
            st.info("No stocks match right now.")
        else:
            plans = []
            for _, r in d.iterrows():
                entry = max(r["close"], r["pivot"] * 1.001)
                plans.append(E.size_plan(entry, r["low10"] * 0.995, total_equity, use_risk, max_stop, pos_value_cap))
            pl = pd.DataFrame(plans, index=d.index).rename(columns={"entry": "entry_px"})
            d = pd.concat([d, pl], axis=1)
            d["status"] = np.where(d["pivot_dist"] > 0, "Above pivot", "Below pivot")
            cols = ["symbol", "industry", "pattern", "status", "rs_rating", "pivot", "pivot_dist", "base_depth",
                    "rvol", "dry_days", "clv", "entry_px", "stop", "stop_pct", "qty", "t2", "t3"]
            d = d.sort_values(["pivot_dist"], key=lambda s: s.abs())[cols]
            st.caption(f"Position sizes risk {use_risk}% of total equity {cur}{total_equity:,}, capped at {pos_cap_pct}% of the sleeve "
                       f"(sidebar risk, capped by market regime), stop = contraction low capped at {max_stop}%. "
                       "Rule-based detection gives false positives. Eyeball every chart in Stock Evaluation.")
            show_df(d, width="stretch", hide_index=True)
            st.download_button("Download CSV", d.to_csv(index=False), "patterns.csv")

elif page == "Industry Groups":
    hdr(f"Industry Group Strength: {market}")
    m = get_metrics()
    if m is not None:
        g = (m.groupby("industry")
             .agg(stocks=("symbol", "count"), median_rs=("rs_rating", "median"),
                  median_3m=("ret_3m", "median"), pct_above_50=("above50", "mean"),
                  pct_near_high=("off_high", lambda s: (s <= 10).mean()))
             .query("stocks >= 3").reset_index())
        if g.empty:
            st.info("Not enough industry data (needs groups with 3+ stocks). Try scanning more stocks.")
        else:
            g["pct_above_50"] = (g["pct_above_50"] * 100).round(0)
            g["pct_near_high"] = (g["pct_near_high"] * 100).round(0)
            g["rank"] = g["median_rs"].rank(ascending=False, method="min").astype(int)
            g = g.sort_values("rank")
            fig = go.Figure(go.Bar(x=g["median_rs"].head(30)[::-1], y=g["industry"].head(30)[::-1],
                                   orientation="h"))
            fig.update_layout(height=700, title="Top groups by median member RS rating",
                              margin=dict(l=10, r=10, t=50, b=10))
            st.plotly_chart(fig, width="stretch")
            show_df(g, width="stretch", hide_index=True)
            pick = st.selectbox("Show members of", g["industry"])
            show_df(m[m["industry"] == pick].sort_values("rs_rating", ascending=False)
                         [["symbol", "close", "rs_rating", "acc_dist", "ret_3m", "off_high", "pattern"]],
                         width="stretch", hide_index=True)

elif page == "Market Direction History":
    hdr(f"Market Direction History: {market}")
    st.caption("Four-state history (confirmed uptrend, uptrend under pressure, rally attempt, correction) rebuilt from index "
               "prices and volume, in the same layout as MarketSmith India's Market Condition History so you can compare.")
    mc1, mc2 = st.columns(2)
    mname = mc1.selectbox("Index", list(mk["indices"]), key=f"mch_idx_{market}")
    mticker = mk["indices"][mname]
    msrc = mc2.radio("Data source", ["Yahoo Finance", "Upload a history file (Investing.com format)"],
                     key=f"mch_src_{market}", horizontal=True)
    mh_df = mh_vol = None
    if msrc.startswith("Upload"):
        mf = st.file_uploader("Index history file (Date, Price, Open, High, Low, Vol., Change %; CSV or tab separated)",
                              type=["csv", "txt", "tsv"], key=f"mch_up_{market}")
        if mf is not None:
            try:
                mh_df = MH.read_investing(mf)
            except Exception as e:
                st.error(f"Could not read that file ({e})")
    else:
        try:
            mh_df = get_history(mticker, "5y")
            if mh_df["Volume"].tail(60).sum() == 0:
                mh_vol = get_history(VOL_PROXY[mticker], "5y")["Volume"] if mticker in VOL_PROXY else None
                if mh_vol is not None:
                    st.caption(f"Yahoo has no volume for {mname}, so volume comes from {VOL_PROXY[mticker]}. Distribution days "
                               "can differ from the index's own volume: upload the Investing.com file to match MarketSmith.")
        except Exception as e:
            st.error(f"Could not load {mname} from Yahoo Finance ({e})")
    if mh_df is not None:
        with st.expander("Rule settings (calibrated to MarketSmith India's Nifty dates)"):
            r1, r2, r3, r4 = st.columns(4)
            prm = dict(pressure_n=r1.number_input("Distribution days for 'under pressure'", 3, 10, MH.DEFAULTS["pressure_n"]),
                       correction_n=r2.number_input("Distribution days for 'correction'", 4, 12, MH.DEFAULTS["correction_n"]),
                       ftd_gain=r3.number_input("Follow-through gain (%)", 0.5, 3.0, MH.DEFAULTS["ftd_gain"], 0.05),
                       ra_sessions=r4.number_input("Rally attempt: sessions after the low", 1, 4, MH.DEFAULTS["ra_sessions"]))
        try:
            mstates, mper, minfo = MH.market_condition_history(mh_df, mh_vol, **prm)
        except ValueError as e:
            st.warning(f"{e}. Yahoo often has no index volume: upload the Investing.com file instead.")
            st.stop()
        cur_state, since = mper.iloc[-1]["state"], mper.iloc[-1]["start"]
        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Current condition", cur_state)
        k2.metric("Since", since.strftime("%d-%b-%Y"))
        k3.metric("Distribution days (this uptrend)", minfo["dist_count"] if minfo["dist_count"] is not None else "n/a")
        k4.metric("Data through", minfo["last_date"].strftime("%d-%b-%Y"))
        warm = mh_df.index[min(len(mh_df) - 1, 120)].strftime("%d-%b-%Y")
        st.caption(f"{len(mh_df)} sessions loaded. Periods before about {warm} depend on a starting assumption (the first "
                   "session is treated as an uptrend), so compare from there onwards. Start dates are the day after the "
                   "signal close, as on MarketSmith.")
        left, right = st.columns([2, 3])
        with left:
            st.subheader("History")
            shown = MH.display_table(mper)
            show_df(shown, width="stretch", hide_index=True, height=620)
            st.download_button("Download CSV", shown.to_csv(index=False), "market_condition_history.csv")
            if st.button("Save this history", key="mch_save"):
                ST.add_snapshot(db, "market-history", market, dict(index=mname, source=msrc, through=str(minfo["last_date"].date())),
                                json.loads(shown.to_json(orient="records")))
                db_save()
                st.toast("History saved (see Saved Data)")
        with right:
            st.subheader("Price with condition bands")
            cut = mh_df.index[-min(len(mh_df), 500)]
            fig = go.Figure(go.Scatter(x=mh_df.loc[cut:].index, y=mh_df.loc[cut:, "Close"], name=mname,
                                       line=dict(color="#111827", width=1.5)))
            for _, r_ in mper.iterrows():
                x1 = r_["end"] if pd.notna(r_["end"]) else mh_df.index[-1]
                if x1 >= cut:
                    fig.add_vrect(x0=max(r_["start"], cut), x1=x1 + pd.Timedelta(days=1), fillcolor=MH.COLOR[r_["state"]],
                                  opacity=0.18, line_width=0)
            fig.update_layout(height=620, margin=dict(l=10, r=10, t=10, b=10), showlegend=False)
            st.plotly_chart(fig, width="stretch", key=f"mch_chart_{market}")
            st.caption("Green: confirmed uptrend | brown: under pressure | grey: rally attempt | red: correction")
        with st.expander("Compare with MarketSmith India", expanded=True):
            st.caption("One row per line: start date, end date, trend (confirmed / pressure / rally / correction). The rows "
                       "below are the ones from your screenshot (Nifty, 31-Mar-2026 to now). Paste more rows from the website "
                       "to test earlier periods.")
            ref = st.text_area("MarketSmith rows", MH.DEFAULT_REFERENCE if mname == "Nifty 50" else "", height=230,
                               key=f"mch_ref_{market}_{mname}")
            cmp_df = MH.compare(ref, mper)
            if len(cmp_df):
                ok = int((cmp_df["Match"] == "✅").sum())
                (st.success if ok == len(cmp_df) else st.warning)(f"{ok} of {len(cmp_df)} reference rows match on start date and trend.")
                show_df(cmp_df, width="stretch", hide_index=True)
        with st.expander("Rules used (and what is not verified)"):
            st.markdown(MARKET_RULES_NOTE)

elif page == "News & Buzz":
    hdr(f"News & Buzz: {market}")
    st.caption("Scans Google News, business publishers and Groww, then picks out which stocks are in the headlines. Use it to "
               "generate ideas: buzz is often late and crowded, and the sentiment score is a crude word count.")
    o1, o2 = st.columns(2)
    days = o1.slider("News window (days)", 1, 7, 3)
    extra = o2.text_input("Extra search (optional)", placeholder="e.g. defence stocks order")
    srcs = news_sources()
    chosen = st.multiselect("Sources", srcs, default=srcs)
    resolve_other = st.checkbox("Look up NSE symbols for companies outside the index (Groww items; slower)", True) \
        if market.startswith("India") else False
    if st.button("Scan news", type="primary", disabled=not chosen):
        with st.spinner("Reading headlines..."):
            st.session_state[f"buzz_{market}"] = run_buzz(days, chosen, extra, resolve_other)
    buzz = st.session_state.get(f"buzz_{market}")
    if buzz is None:
        st.info("Press the button to run a scan of the latest business headlines.")
    else:
        st.caption(f"Scanned {buzz['n_items']} headlines at {buzz['when']}.")
        with st.expander("Source status", expanded=bool((buzz["status"]["note"] != "ok").any())):
            show_df(buzz["status"], width="stretch", hide_index=True)
        agg = buzz["agg"]
        if agg.empty:
            st.info("No index stocks were recognised in the results.")
        else:
            show_df(agg[["symbol", "company", "event_type", "event_summary", "in_index", "news", "sources", "sentiment", "order_win", "buzz"]]
                         .head(40), width="stretch", hide_index=True)
            top = agg["symbol"].head(15).tolist()
            pick = st.multiselect("Research these stocks", top, default=top[:5])
            if pick:
                st.subheader("Quick research")
                with st.spinner("Pulling prices and fundamentals..."):
                    qr = pd.DataFrame([quick_row(s) for s in pick])
                show_df(qr, width="stretch", hide_index=True)
                for s in pick:
                    r_ = agg[agg["symbol"] == s].iloc[0]
                    st.caption(r_["event_summary"])
                    with st.expander(f"{s}: {r_['news']} headlines, {r_['sources']} sources, sentiment {r_['sentiment']:+.2f}"):
                        for it in r_["heads"][:6]:
                            st.markdown(f"- [{it['title']}]({it['link']}) ({it['source']})")
                b1, b2, b3, b4 = st.columns(4)
                if b1.button("Add to watchlist", key="nb_add"):
                    n = sum(ST.add_watch(db, market, s) for s in pick)
                    db_save()
                    st.toast(f"Added {n} to the watchlist")
                if b2.button("Add to Analyze Manually", key="nb_manual", type="primary"):
                    n = 0
                    for s in pick:
                        r_ = agg[agg["symbol"] == s].iloc[0]
                        n += int(_add_list("manual_analysis", s, r_["event_summary"], r_["event_type"]))
                    db_save()
                    st.toast(f"Added {n} to Manual Analysis")
                b3.button(pbl("Analyze in the Playbook"), key="nb_pb", on_click=send_to_playbook, args=(pick,))
                if b4.button("Save this scan", key="nb_save"):
                    ST.add_snapshot(db, "news", market, dict(when=buzz["when"], items=buzz["n_items"]),
                                    json.loads(agg.drop(columns="heads").head(40).to_json(orient="records")))
                    db_save()
                    st.toast("Scan saved (see Saved Data)")

elif page == "Research":
    hdr(f"Research: {market}")
    confirmed = unlocked
    if confirmed:
        st.success(f"{mk['bench_name']} is in a CONFIRMED UPTREND (risk cap {risk_cap}%). Breakout strategies are on.")
    else:
        st.warning(f"{mk['bench_name']} is **{mstate}** (risk cap {risk_cap}%). Breakout strategies are "
                   "switched off. Use the defensive research below: build watch lists, hold more cash, keep adding to "
                   "the long-term core.")
    force = False if confirmed else st.checkbox("Show the uptrend strategies anyway (not recommended)", False)
    m = get_metrics()
    if m is not None:
        with st.expander("Filters", expanded=True):
            f1, f2, f3 = st.columns(3)
            pmin = f1.number_input(f"Min price ({cur})", 0.0, 1e7, 0.0)
            pmax = f1.number_input(f"Max price ({cur})", 0.0, 1e7, 1e7)
            cmin = f2.number_input(f"Min market cap ({cur} {mk['mcap_unit']})", 0.0, 1e9, 0.0)
            cmax = f2.number_input(f"Max market cap ({cur} {mk['mcap_unit']})", 0.0, 1e9, 1e9)
            rs_min = f3.slider("Min RS rating", 1, 99, 60)
            inds = st.multiselect("Industries (blank = all)", sorted(m["industry"].unique()))
            g1, g2, g3 = st.columns(3)
            vol_x = g1.number_input("Min volume vs 1-month average (x)", 1.0, 6.0, 1.5, 0.1)
            min_to_r = g2.number_input(f"Min traded value ({cur} {unit})", 0.0, 5000.0, mk["min_to"], key=f"rto_{market}")
            max_fund = g3.slider("Max stocks to fetch fundamentals for", 10, 80, 30)
        base = m[(m["close"] >= pmin) & (m["close"] <= pmax) & (m["rs_rating"] >= rs_min) & (m["turnover"] >= min_to_r)]
        if inds:
            base = base[base["industry"].isin(inds)]

        def mcap_ok(ev):
            return ev["mcap_u"] is None or (cmin <= ev["mcap_u"] <= cmax)
        results = {}
        run = False
        if confirmed or force:
            strategies = st.multiselect(
                "Strategies", ["CANSLIM + volume breakout", "PEAD + high volume",
                               "Big orders + high volume",
                               f"Demerger + volume (market cap > {cur}500 {mk['mcap_unit']})"],
                default=["CANSLIM + volume breakout"])
            bulk_f = block_f = None
            dem_text = ""
            use_news = True
            if any(s.startswith("Big orders") for s in strategies):
                with st.expander("Big-order data", expanded=True):
                    if market.startswith("India"):
                        st.caption("Download the day's bulk and block deal files from the NSE website (Reports > Bulk and "
                                   "Block Deals) and upload them. Bulk buys above 0.5% of equity and block buys of "
                                   "₹25 Cr or more qualify. Delivery % (above 50%) is not checked: verify it on NSE.")
                        bulk_f = st.file_uploader("Bulk deals file (CSV)", type=["csv", "xlsx"], key="bulk_f")
                        block_f = st.file_uploader("Block deals file (CSV)", type=["csv", "xlsx"], key="block_f")
                    use_news = st.checkbox("Also include order-win headlines from the news scan", True)
            if any(s.startswith("Demerger") for s in strategies):
                dem_text = st.text_input("Demerged / spun-off symbols to check (comma separated)", "",
                                         help="There is no free list of demergers, so enter the symbols you know about.")
            run = st.button("Run research", type="primary", disabled=not strategies)
            if run:
                with st.spinner("Running the strategies..."):
                    for strat in strategies:
                        if strat.startswith("CANSLIM"):
                            results["CANSLIM + volume breakout"] = strat_canslim(base, vol_x, max_fund, mcap_ok)
                        elif strat.startswith("PEAD"):
                            results["PEAD + high volume"] = strat_pead(base, vol_x, max_fund, mcap_ok)
                        elif strat.startswith("Big orders"):
                            results["Big orders + high volume"] = strat_big_orders(
                                bulk_f, block_f, use_news, vol_x, pmin, pmax, mcap_ok)
                        else:
                            results["Demerger + volume"] = strat_demerger(dem_text, vol_x)
        else:
            dopts = st.multiselect("Defensive research", [
                "Resilient leaders (RS line at a new high)", "Bases forming (watch list only)",
                "Strongest industry groups", "Core accumulation pullbacks (quality)"],
                default=["Resilient leaders (RS line at a new high)", "Bases forming (watch list only)"])
            run = st.button("Run defensive research", type="primary", disabled=not dopts)
            if run:
                with st.spinner("Running..."):
                    b0 = m[(m["close"] >= pmin) & (m["close"] <= pmax)]
                    if inds:
                        b0 = b0[b0["industry"].isin(inds)]
                    cols_ = ["symbol", "industry", "close", "chg_1d", "rs_rating", "off_high", "ret_3m", "turnover", "pattern"]
                    for o in dopts:
                        if o.startswith("Resilient"):
                            d_ = b0[(b0["rs_rating"] >= 85) & b0["above50"] & b0["rs_line_high"] & (b0["off_high"] <= 10)]
                            results["Resilient leaders"] = d_.sort_values("rs_rating", ascending=False)[cols_].head(40)
                        elif o.startswith("Bases"):
                            d_ = b0[(b0["pattern"] != "") & (b0["rs_rating"] >= 80) & b0["above200"]]
                            results["Bases forming"] = d_.sort_values("rs_rating", ascending=False)[cols_].head(40)
                        elif o.startswith("Strongest"):
                            g = (m.groupby("industry").agg(stocks=("symbol", "count"), median_rs=("rs_rating", "median"),
                                                           median_3m=("ret_3m", "median"),
                                                           pct_above_50=("above50", "mean")).query("stocks >= 3")
                                 .sort_values("median_rs", ascending=False).head(12).reset_index())
                            g["pct_above_50"] = (g["pct_above_50"] * 100).round(0)
                            results["Strongest industry groups"] = g
                        else:
                            d_ = b0[b0["above200"] & (b0["off_high"].between(12, 35)) & (b0["rs_rating"] >= 50)]
                            rows = []
                            for _, r in d_.sort_values("rs_rating", ascending=False).head(max_fund).iterrows():
                                ev = fund_eval(r["symbol"])
                                if ev["tests"]["roe"] and mcap_ok(ev) and ev["tests"]["profit_qoq"] is not False:
                                    rows.append({"symbol": r["symbol"], "industry": r["industry"], "close": r["close"],
                                                 "RS": r["rs_rating"], "off high %": r["off_high"],
                                                 "ROE %": round(ev["roe"], 1),
                                                 "Mcap": None if ev["mcap_u"] is None else round(ev["mcap_u"])})
                            results["Core accumulation pullbacks"] = pd.DataFrame(rows)
        rkey = f"research::{market}"
        if run:
            st.session_state[rkey] = dict(results=results, when=dt.datetime.now().strftime("%d %b %H:%M"),
                                          regime=mstate)
        saved_r = st.session_state.get(rkey)
        if saved_r:
            st.caption(f"Results from {saved_r['when']} (market regime then: {saved_r['regime']}).")
            for name, df_ in saved_r["results"].items():
                st.subheader(f"{name} ({len(df_)})")
                if df_.empty:
                    st.info("Nothing matched. In quiet markets that is normal: breakouts on volume are rare.")
                elif "symbol" in df_:
                    show_results(df_, name.replace(" ", "_"))
                else:
                    show_df(df_, width="stretch", hide_index=True)
            if st.button("Save this research", key="save_research"):
                recs = []
                for name, df_ in saved_r["results"].items():
                    recs += [dict(r, strategy=name) for r in json.loads(df_.to_json(orient="records"))]
                ST.add_snapshot(db, "research", market, dict(when=saved_r["when"], regime=saved_r["regime"]), recs)
                db_save()
                st.toast("Research saved (see Saved Data)")
            st.caption("Screens produce candidates, not buy signals. Open each one in the Playbook for the entry plan, stop "
                       "and exit rules, and check fundamentals, deals and news yourself before acting.")

elif page == "Manual Analysis":
    hdr("Manual Analysis & Decision Routing (India NSE)")
    st.caption("Flow: 1) Check US Market Direction -> 2) Check India Market Direction -> 3) Scan News & single-line events -> "
               "4) Manual Analysis -> 5) Route to Watchlist, BUY List, or SELL List.")
    q_rows = db.get("manual_analysis", [])
    if not q_rows:
        st.info("No stocks in Manual Analysis yet. Send candidates from News & Buzz, or add a symbol below.")
    else:
        qdf = pd.DataFrame(q_rows)
        show_df(qdf, width="stretch", hide_index=True)
        syms_q = [r["symbol"] for r in q_rows]
        sel_sym = st.selectbox("Select stock to decide", syms_q, key="ma_sel")
        cur_item = next(r for r in q_rows if r["symbol"] == sel_sym)
        st.write(f"**Summary:** {cur_item.get('event_summary') or cur_item.get('event_type', 'Other')}")
        note_in = st.text_input("Manual analysis notes / thesis", value=cur_item.get("note", ""), key="ma_note")
        c1, c2, c3, c4 = st.columns(4)
        if c1.button("Move to Watchlist", key="ma_wl"):
            ST.add_watch(db, INDIA_MARKET, sel_sym)
            db["manual_analysis"] = [r for r in q_rows if r["symbol"] != sel_sym]
            db_save()
            st.rerun()
        if c2.button("Move to BUY List", key="ma_buy", type="primary"):
            _add_list("buy_list", sel_sym, cur_item.get("event_summary", ""), cur_item.get("event_type", "Other"), note_in)
            db["manual_analysis"] = [r for r in q_rows if r["symbol"] != sel_sym]
            db_save()
            st.rerun()
        if c3.button("Move to SELL List", key="ma_sell"):
            _add_list("sell_list", sel_sym, cur_item.get("event_summary", ""), cur_item.get("event_type", "Other"), note_in)
            db["manual_analysis"] = [r for r in q_rows if r["symbol"] != sel_sym]
            db_save()
            st.rerun()
        if c4.button("Remove from queue", key="ma_rm"):
            db["manual_analysis"] = [r for r in q_rows if r["symbol"] != sel_sym]
            db_save()
            st.rerun()
    st.markdown("---")
    t_buy, t_sell = st.tabs(["BUY List", "SELL List"])
    with t_buy:
        bdf = pd.DataFrame(db.get("buy_list", []))
        if bdf.empty:
            st.caption("BUY List is empty.")
        else:
            show_df(bdf, width="stretch", hide_index=True)
    with t_sell:
        sdf = pd.DataFrame(db.get("sell_list", []))
        if sdf.empty:
            st.caption("SELL List is empty.")
        else:
            show_df(sdf, width="stretch", hide_index=True)

elif page == "Watchlist":
    hdr(f"Watchlist: {market}")
    items = [w for w in db["watchlist"] if w["market"] == market]
    if not items:
        st.info("Your watchlist is empty. Add stocks from Stock Evaluation, News & Buzz or Research.")
    else:
        with st.spinner("Updating prices..."):
            rows = [{"Symbol": w["symbol"], "Added": str(w["added"])[:10], "Note": w.get("note", ""),
                     "Remove": False, **watch_status(w["symbol"])} for w in items]
        wdf = pd.DataFrame(rows)
        ed = st.data_editor(wdf, hide_index=True, key=f"wled_{market}_{len(items)}",
                            disabled=[c for c in wdf.columns if c not in ("Note", "Remove")])
        c1, c2 = st.columns(2)
        if c1.button("Save notes / remove ticked"):
            notes = dict(zip(ed["Symbol"], ed["Note"]))
            for w in db["watchlist"]:
                if w["market"] == market and w["symbol"] in notes:
                    w["note"] = notes[w["symbol"]] or ""
            ST.remove_watch(db, market, ed[ed["Remove"]]["Symbol"].tolist())
            db_save()
            st.rerun()
        c2.button(pbl("Analyze all in the Playbook"), on_click=send_to_playbook, args=([w["symbol"] for w in items][:20],))
    st.subheader("Recently viewed")
    rec = [r["symbol"] for r in db["recent"] if r["market"] == market]
    if rec:
        st.write(", ".join(rec[:30]))
        pick = st.multiselect("Add to the watchlist", [s for s in rec if s not in [w["symbol"] for w in items]])
        if st.button("Add selected", disabled=not pick):
            for s in pick:
                ST.add_watch(db, market, s)
            db_save()
            st.rerun()
    else:
        st.caption("Stocks you look up in Stock Evaluation or the Playbook appear here automatically.")

elif page == "Favorite Links":
    hdr("Favorite Links")
    db.setdefault("links", [])
    links = db["links"]
    LINK_CATS = ["News", "Research", "Charts", "Data", "Brokers", "Learning", "Other"]
    STARTER = [
        ("Screener.in", "https://www.screener.in", "Run the CANSLIM query, then export the results", "Research"),
        ("NSE bulk and block deals", "https://www.nseindia.com/report-detail/display-bulk-and-block-deals",
         "Daily bulk and block deal files for the Big orders strategy", "Data"),
        ("Groww: stocks in news", "https://groww.in/market-news/stocks", "Stocks in the news today", "News"),
        ("MarketSmith India: Market Condition History", "https://marketsmithindia.com/mstool/marketconditionhistory.jsp#/",
         "Compare this app's market direction history", "Research"),
        ("Moneycontrol: US markets", "https://www.moneycontrol.com/us-markets/", "US indexes and market news", "News"),
        ("TradingView", "https://www.tradingview.com", "Charts and price alerts", "Charts"),
        ("Yahoo Finance", "https://finance.yahoo.com", "Quotes and price history (the app's free data source)", "Data")]

    def clean_url(u):
        u = (u or "").strip()
        if not u:
            return None
        if not u.lower().startswith(("http://", "https://")):
            u = "https://" + u
        return u if "." in urlparse(u).netloc else None

    def add_link(name, url, desc, cat):
        links.append(dict(id=uuid.uuid4().hex[:8], name=name, url=url, description=desc, category=cat,
                          added=dt.date.today().isoformat()))
    with st.expander("➕ Add a link", expanded=not links):
        with st.form("add_link", clear_on_submit=True):
            f1, f2 = st.columns(2)
            nm = f1.text_input("Name", placeholder="e.g. Screener.in")
            url_in = f2.text_input("Link (URL)", placeholder="https://www.screener.in")
            desc = st.text_input("Description", placeholder="What is it good for? e.g. Run the CANSLIM query and export the results")
            g1, g2 = st.columns(2)
            known = sorted({l.get("category", "Other") for l in links} | set(LINK_CATS))
            cat = g1.selectbox("Category", known, index=known.index("Other"))
            newcat = g2.text_input("Or a new category (optional)")
            if st.form_submit_button("Save link", type="primary"):
                u = clean_url(url_in)
                if not u:
                    st.error("Please enter a valid link, for example https://www.screener.in")
                elif not (nm.strip() or desc.strip()):
                    st.error("Add a name or a description, so you can recognise the link later.")
                elif any(l["url"].rstrip("/").lower() == u.rstrip("/").lower() for l in links):
                    st.warning("That link is already saved.")
                else:
                    name = nm.strip() or desc.strip()[:40] or urlparse(u).netloc
                    add_link(name, u, desc.strip(), newcat.strip() or cat)
                    db_save()
                    st.success(f"Saved: {name}")
    if not links:
        st.info("No links yet. Add your own above, or start with a few useful ones.")
        if st.button("Add suggested starter links", type="primary", key="lnk_starter"):
            for n_, u_, d_, c_ in STARTER:
                add_link(n_, u_, d_, c_)
            db_save()
            st.rerun()
    else:
        t_open, t_edit = st.tabs(["Open", "Edit or delete"])
        with t_open:
            q1, q2 = st.columns([2, 1])
            q = q1.text_input("Search your links", key="lnk_q", placeholder="name, description or website")
            cats_f = q2.multiselect("Category", sorted({l["category"] for l in links}), key="lnk_cat")
            view = [l for l in links
                    if (not q or q.lower() in " ".join([l["name"], l["description"], l["url"], l["category"]]).lower())
                    and (not cats_f or l["category"] in cats_f)]
            view.sort(key=lambda l: (l["category"].lower(), l["name"].lower()))
            st.caption(f"{len(view)} of {len(links)} links")
            for i0 in range(0, len(view), 3):
                for col, l in zip(st.columns(3), view[i0:i0 + 3]):
                    with col:
                        with st.container(border=True):
                            st.markdown(f"**{l['name']}**")
                            if l["description"]:
                                st.caption(l["description"])
                            st.caption(f"🏷️ {l['category']}  ·  {urlparse(l['url']).netloc}")
                            st.link_button("Open ↗", l["url"])
        with t_edit:
            cat_opts = sorted({l["category"] for l in links} | set(LINK_CATS))
            ldf = pd.DataFrame([{"ID": l["id"], "Name": l["name"], "Description": l["description"],
                                 "Category": l["category"], "Link": l["url"], "Delete": False} for l in links])
            ved = st.data_editor(ldf, hide_index=True, disabled=["ID"], key=f"lnk_ed_{len(links)}_{st.session_state.get('lnk_ver', 0)}",
                                 column_config={"Category": st.column_config.SelectboxColumn(options=cat_opts),
                                                "Delete": st.column_config.CheckboxColumn(help="Tick, then press Save changes"),
                                                "ID": st.column_config.TextColumn(width="small")})
            e1, e2 = st.columns([1, 3])
            if e1.button("Save changes", key="lnk_save", type="primary"):
                byid = {r["ID"]: r for _, r in ved.iterrows()}
                new, bad = [], 0
                for l in links:
                    r = byid.get(l["id"])
                    if r is None or r["Delete"]:
                        continue
                    u = clean_url(r["Link"])
                    if not u:
                        bad += 1
                        new.append(l)
                        continue
                    nm_ = str(r["Name"]).strip() if pd.notna(r["Name"]) else ""
                    new.append(dict(l, name=nm_ or l["name"], url=u,
                                    description=str(r["Description"]).strip() if pd.notna(r["Description"]) else "",
                                    category=(str(r["Category"]).strip() if pd.notna(r["Category"]) else "") or "Other"))
                db["links"] = new
                db_save()
                st.session_state["lnk_ver"] = st.session_state.get("lnk_ver", 0) + 1
                if bad:
                    st.warning(f"{bad} link(s) had an invalid address and were left unchanged.")
                st.rerun()
            e2.download_button("Download my links (CSV)", ldf.drop(columns=["Delete"]).to_csv(index=False), "favorite_links.csv")

elif page == "Saved Data":
    hdr("Saved data & backup")
    st.caption(f"Saved to {ST.PATH} on the machine running the app. On Streamlit Community Cloud that file is wiped when the "
               "app restarts or is redeployed, so download a backup regularly, or run the app on your own computer.")
    c1, c2 = st.columns(2)
    c1.download_button("Download backup (JSON)", ST.export_bytes(db), "market_lab_backup.json")
    upb = c2.file_uploader("Restore from a backup", type="json", key="restore_file")
    if upb is not None and st.session_state.get("restored") != (upb.name, upb.size):
        try:
            new = ST.import_bytes(upb.read())
            db.clear()
            db.update(new)
            db_save()
            st.session_state["restored"] = (upb.name, upb.size)
            st.rerun()
        except Exception as e:
            st.error(f"Could not read that backup ({e})")
    st.write(f"Watchlist: {len(db['watchlist'])} | favorite links: {len(db['links'])} | recently viewed: {len(db['recent'])} | positions: "
             f"{len(db['positions'])} | research snapshots: {len(db['snapshots'])} | market-direction days logged: "
             f"{len({e['date'] for e in db['regime_log']})}")
    t1, t2 = st.tabs(["Research snapshots", "Market direction history"])
    with t1:
        snaps = list(reversed(db["snapshots"]))
        if not snaps:
            st.info("Nothing saved yet. Use 'Save this research' or 'Save this scan'.")
        else:
            labels = [f"{s['when']} | {s['kind']} | {s['market']} ({len(s['records'])} rows)" for s in snaps]
            i = labels.index(st.selectbox("Snapshot", labels))
            st.json(snaps[i]["meta"], expanded=False)
            show_df(pd.DataFrame(snaps[i]["records"]), width="stretch", hide_index=True)
            if st.button("Delete this snapshot"):
                db["snapshots"] = [s for s in db["snapshots"] if s is not snaps[i]]
                db_save()
                st.rerun()
    with t2:
        flat = [dict(date=e["date"], market=e["market"], **r) for e in db["regime_log"] for r in e["rows"]]
        if not flat:
            st.info("History builds up each day you open the Global Overview page.")
        else:
            h = pd.DataFrame(flat).sort_values("date", ascending=False)
            show_df(h.head(300), width="stretch", hide_index=True)

elif page == "CANSLIM Screen":
    hdr(f"CANSLIM Screen: {market}")
    st.caption("Your Screener.in query, built in. Price and volume tests run on the scanned universe; fundamentals come "
               "from Yahoo Finance quarterly statements (no Screener.in run needed). FII/DII holding change is not "
               "available from Yahoo, so check it by hand for the finalists.")
    m = get_metrics()
    if m is not None:
        c1, c2, c3 = st.columns(3)
        min_mcap = c1.number_input(f"Min market cap ({cur} {mk['mcap_unit']})", 0.0, 1e7, mk["min_mcap"], key=f"cs_mc_{market}")
        vol_x = c2.number_input("Volume vs 1-month average (x)", 1.0, 5.0, 1.5, 0.1)
        max_check = c3.slider("Max stocks to check fundamentals for", 10, 100, 40,
                              help="Yahoo is queried one stock at a time, so keep it modest.")
        cand = m[m["uptrend"] & (m["rvol21"] >= vol_x)].sort_values("rs_rating", ascending=False)
        st.write(f"**Step 1 - price and volume:** {len(cand)} of {len(m)} stocks have price > 50-DMA > 200-DMA and volume "
                 f">= {vol_x}x the 1-month average. Fundamentals will be checked for the top {min(max_check, len(cand))} by RS rating.")
        rkey = f"cs::{MKEY}"
        if st.button("Step 2 - run the fundamentals check", disabled=cand.empty):
            rows, bar = [], st.progress(0.0, text="Fetching quarterly results...")
            todo = cand.head(max_check)
            for i, (_, r) in enumerate(todo.iterrows()):
                ev = F.evaluate(fund_cached(r["symbol"] + mk["suffix"]), min_mcap, mk["mcap_div"])
                t = ev["tests"]
                tick = lambda v: "✅" if v else ("❌" if v is False else "—")
                rows.append({"Symbol": r["symbol"], "Industry": r["industry"], "Close": r["close"],
                             "RS rating": r["rs_rating"], "Vol x 1M avg": r["rvol21"],
                             "EPS YoY %": None if ev["eps_pct"] is None else round(ev["eps_pct"], 1),
                             "Sales YoY %": None if ev["sales_pct"] is None else round(ev["sales_pct"], 1),
                             "Profit up QoQ": tick(t["profit_qoq"]),
                             "ROE %": None if ev["roe"] is None else round(ev["roe"], 1),
                             f"Mcap ({mk['mcap_unit']})": None if ev["mcap_u"] is None else round(ev["mcap_u"]),
                             "EPS>+25%": tick(t["eps"]), "Sales>+20%": tick(t["sales"]),
                             "ROE>17": tick(t["roe"]), "Mcap ok": tick(t["mcap"]),
                             "Result": ev["result"], "Note": ev["note"]})
                bar.progress((i + 1) / len(todo), text=f"Checked {i + 1} of {len(todo)}")
            bar.empty()
            st.session_state[rkey] = pd.DataFrame(rows)
        res = st.session_state.get(rkey)
        if res is not None and len(res):
            order = res["Result"].map(lambda x: 0 if x == "PASS" else (1 if x.startswith("PARTIAL") else (3 if x == "FAIL" else 2)))
            res = res.assign(_o=order).sort_values(["_o", "RS rating"], ascending=[True, False]).drop(columns="_o")
            passed = res[res["Result"] == "PASS"]["Symbol"].tolist()
            partial = res[res["Result"].str.startswith("PARTIAL")]["Symbol"].tolist()
            st.success(f"{len(passed)} pass every fundamental test: " + (", ".join(passed) or "none") +
                       f". {len(partial)} are partial (Yahoo data missing, check them on Screener.in).")
            show_df(res, width="stretch", hide_index=True)
            st.download_button("Download CSV", res.to_csv(index=False), "canslim_screen.csv")
            send = passed + partial
            if send:
                st.button(pbl("Analyze passes and partials in the Playbook"), key="cs_send",
                          on_click=lambda: st.session_state.update(
                              {f"pbs_{market}": ", ".join(send), "page": "Playbook"}))
            st.caption("Tests: EPS > prior-year quarter x1.25, sales > x1.20, net profit above the previous quarter, "
                       "ROE > 17, market cap above your minimum. Yahoo's Indian quarterly data is often partial, so "
                       "a missing value shows as a dash and is never counted as a pass. 'EPS proxied by net profit' "
                       "means Yahoo had no EPS line.")

elif page == "Playbook":
    hdr(f"Multi-Catalyst Playbook: {market}")
    st.caption("Regime and liquidity gate, trend floor, volume triggers, 3-tranche entries and the 4-layer exit system. "
               "Fundamental catalysts (CANSLIM, PEAD, demerger, bulk/block deals) can't be fetched, so tick them yourself "
               "in the table. Risk is measured on total equity; position size is capped by the sleeve, the position cap and the "
               "cash still deployable (holdings on the Positions page are deducted).")
    SCREENER_QUERY = """EPS latest quarter > EPS preceding year quarter * 1.25 AND
Sales latest quarter > Sales preceding year quarter * 1.20 AND
Net profit > Net profit preceding quarter AND
Return on equity > 17 AND
Current price > DMA 50 AND
DMA 50 > DMA 200 AND
Volume > Volume 1month average * 1.5 AND
(Change in FII holding > 0 OR Change in DII holding > 0) AND
Market Capitalization > 200"""
    canslim = set()
    if market.startswith("India"):
        with st.expander("Optional: import your Screener.in list (more accurate fundamentals)", expanded=False):
            st.markdown("1. On screener.in open **Screens → Create a new screen**, paste this query and run it.")
            st.code(SCREENER_QUERY, language="text")
            st.markdown("2. Click **Export** on the results, then upload the file here (or paste the NSE symbols). "
                        "Every stock in the file has passed all the fundamental tests; the app adds the price "
                        "and volume checks, the regime gate and the entry and exit plan. "
                        "Your playbook also asks for 3-year profit CAGR above 20%. You can add "
                        "`Profit growth 3Years > 20` to the query to cover it.")
            fup = st.file_uploader("Screener.in export (.xlsx or .csv)", type=["xlsx", "csv"], key="scr_file")
            pasted = st.text_area("...or paste NSE symbols (comma or space separated)", key="scr_paste")
            if fup is not None:
                try:
                    rows = S.read_rows(fup, fup.name)
                    try:
                        uni_df = fetch_universe("Nifty 500")
                    except Exception:
                        uni_df = None
                    with st.spinner("Matching companies to NSE symbols..."):
                        got, verify, unmatched = S.resolve(rows, uni_df, name_search)
                    canslim |= set(got)
                    st.success(f"{len(got)} symbols read from the file.")
                    if verify:
                        st.warning("Matched by name search, please verify: " + "; ".join(verify))
                    if unmatched:
                        st.warning("Could not match (paste their NSE symbols above): " + ", ".join(unmatched))
                except Exception as e:
                    st.error(f"Could not read that file ({e}).")
            for t in pasted.replace(",", " ").split():
                canslim.add(S.clean_symbol(t))
            if canslim:
                st.write(f"**{len(canslim)} CANSLIM stocks:** " + ", ".join(sorted(canslim)))
                st.button(pbl("Analyze these in the Playbook"), key="scr_use",
                          on_click=lambda: st.session_state.update(
                              {f"pbs_{market}": ", ".join(sorted(canslim))}))
    else:
        st.info("The Screener.in CANSLIM filter is India-only. For US stocks, tick the catalyst yourself in the table.")
    st.subheader("Candidate pool: CANSLIM, PEAD, Big orders and Demerger in one place")
    st.caption("Build the pool, then click a row to see its chart: candles, 50-day and 200-day averages, and volume in "
               "green (up days) and red (down days).")
    pool_key = f"pool::{market}"
    with st.expander("Pool settings", expanded=pool_key not in st.session_state):
        p1, p2, p3 = st.columns(3)
        pcats = p1.multiselect("Catalysts", POOL_CATS, default=POOL_CATS, key=f"pool_cats_{market}")
        p_rs = p2.slider("Min RS rating", 1, 99, 60, key=f"pool_rs_{market}")
        p_vol = p3.number_input("Min volume vs 1-month average (x)", 1.0, 6.0, 1.5, 0.1, key=f"pool_vol_{market}")
        q1, q2, q3 = st.columns(3)
        p_cmin = q1.number_input(f"Min market cap ({cur} {mk['mcap_unit']})", 0.0, 1e9, 0.0, key=f"pool_cmin_{market}")
        p_cmax = q2.number_input(f"Max market cap ({cur} {mk['mcap_unit']})", 0.0, 1e9, 1e9, key=f"pool_cmax_{market}")
        p_fund = q3.slider("Stocks to check fundamentals for, per catalyst", 10, 60, 25, key=f"pool_fund_{market}")
        p_bulk = p_block = None
        p_news = True
        p_dem = ""
        if "Big orders" in pcats:
            if market.startswith("India"):
                p_bulk = st.file_uploader("Bulk deals file from NSE (CSV)", type=["csv", "xlsx"], key="pool_bulk")
                p_block = st.file_uploader("Block deals file from NSE (CSV)", type=["csv", "xlsx"], key="pool_block")
            p_news = st.checkbox("Include order-win headlines from the news scan", True, key="pool_news")
        if "Demerger" in pcats:
            p_dem = st.text_input("Demerged / spun-off symbols (comma separated)", "", key=f"pool_dem_{market}",
                                  help="There is no free list of demergers, so enter the ones you know about.")
    if st.button("Build the pool from all catalysts", type="primary", key="pool_build", disabled=not pcats):
        pm_ = get_metrics()
        if pm_ is not None:
            with st.spinner("Running every catalyst and checking each stock (this can take a few minutes)..."):
                tbl_ = build_pool(pm_, pcats, p_rs, p_vol, p_fund, p_cmin, p_cmax, p_bulk, p_block, p_news, p_dem, canslim)
            st.session_state[pool_key] = dict(table=tbl_, when=dt.datetime.now().strftime("%d %b %H:%M"), state=mstate)
            st.session_state[f"poolmap::{market}"] = (
                {r["symbol"]: POOL_TO_CATALYST[r["Catalysts"].split(", ")[0]] for _, r in tbl_.iterrows()}
                if len(tbl_) else {})
    pool = st.session_state.get(pool_key)
    if pool is not None:
        pdf = pool["table"]
        st.caption(f"Pool built {pool['when']} (market then: {pool['state']}). {len(pdf)} stocks. Stocks with more than one "
                   "catalyst are listed first.")
        if pdf.empty:
            st.info("No stock passed any catalyst right now. In quiet markets that is normal.")
        else:
            f1, f2 = st.columns(2)
            fcat = f1.multiselect("Show catalysts", POOL_CATS, default=POOL_CATS, key=f"pool_fcat_{market}")
            fstat = f2.selectbox("Status filter", ["All", "Entry signals and setups only"], key=f"pool_fstat_{market}")
            view = pdf[pdf["Catalysts"].apply(lambda s_: any(c_ in s_ for c_ in fcat))]
            if fstat != "All":
                view = view[view["Status"].str.startswith(("ENTRY", "TECHNICAL", "SETUP"))]
            view = view.reset_index(drop=True)
            ev_ = show_df(view.drop(columns=["Evidence"]), on_select="rerun", selection_mode="single-row",
                               key=f"pool_tbl_{market}", hide_index=True, width="stretch")
            sel_rows = ev_.selection.rows if ev_ is not None else []
            chosen = view.iloc[sel_rows[0]]["symbol"] if sel_rows and sel_rows[0] < len(view) else None
            if chosen is None and len(view):
                pick_ = st.selectbox("Or pick a stock to chart", [""] + view["symbol"].tolist(), key=f"pool_pick_{market}")
                chosen = pick_ or None
            if chosen:
                r_ = view[view["symbol"] == chosen].iloc[0]
                st.subheader(f"{chosen}: {r_['Catalysts']}")
                st.write(f"**{r_['Status']}**  |  close {cur}{r_['Close']:,}  |  RS {r_['RS'] if pd.notna(r_['RS']) else 'n/a'}  |  "
                         f"market cap {r_['Mcap'] if pd.notna(r_['Mcap']) else 'n/a'} {mk['mcap_unit']}")
                try:
                    dfc = get_history(chosen + mk["suffix"])
                    fig_ = candle_chart(dfc.tail(300), f"{chosen}")
                    if pd.notna(r_["Pivot"]):
                        fig_.add_hline(y=r_["Pivot"], line_dash="dot", line_color="#6b7280", annotation_text="pivot",
                                       row=1, col=1)
                    st.plotly_chart(fig_, width="stretch", key=f"pool_chart_{market}_{chosen}")
                    st.caption("Amber line: 50-day average. Blue line: 200-day average (needs 200 sessions of history). "
                               "Volume bars: green on up days, red on down days.")
                except Exception as e:
                    st.warning(f"Could not load the chart for {chosen} ({e})")
                for line_ in r_["Evidence"].split(" || "):
                    st.markdown("- " + line_)
                b1, b2, b3, b4 = st.columns(4)
                b4.button("Open the full evaluation chart", key=f"pool_eval_{chosen}",
                          on_click=lambda s_=chosen: st.session_state.update({f"sym_{market}": s_, "page": "Stock Evaluation"}))
                b1.button("Show the full entry and exit plan below", key=f"pool_plan_{chosen}",
                          on_click=lambda s_=chosen: st.session_state.update({f"pbs_{market}": s_}))
                b2.button("Add to watchlist", key=f"pool_wl_{chosen}", on_click=_add_wl, args=(chosen,))
                if b3.button("Save this pool", key="pool_save"):
                    ST.add_snapshot(db, "playbook-pool", market, dict(when=pool["when"], state=pool["state"]),
                                    json.loads(pdf.to_json(orient="records")))
                    db_save()
                    st.toast("Pool saved (see Saved Data)")
    st.markdown("---")
    st.subheader("Detailed entry and exit plan")
    poolmap = st.session_state.get(f"poolmap::{market}", {})
    txt = st.text_input("Stocks to analyze (comma or space separated)", mk["default_watch"], key=f"pbs_{market}")
    syms = []
    for t in txt.replace(",", " ").split():
        t = t.strip().upper()
        t = t.replace(mk["suffix"], "") if mk["suffix"] else t.replace(".", "-")
        if t and t not in syms:
            syms.append(t)
    o1, o2, o3 = st.columns(3)
    horizon = o1.radio("Trade horizon", ["Swing / PEAD (1-6 months)", "Compounder / demerger (6-18+ months)"])
    cash_left = max(deployable - st.session_state.get(f"pos_out::{market}", 0.0), 0.0)
    o2.metric("Cash left in the sleeve", f"{cur}{cash_left:,.0f}", help="Deployable cash minus the cost of holdings on the Positions page")
    min_to_pb = o3.number_input(f"Min traded value ({cur} {unit})", 0.0, 5000.0, mk["min_to"], key=f"pbmin_{market}")
    if not syms:
        st.info("Enter at least one symbol.")
        st.stop()
    if any([ST.add_recent(db, market, x_, move=False) for x_ in syms]):
        db_save()
    auto_f = st.checkbox("Check CANSLIM fundamentals automatically (Yahoo Finance data)", True, key=f"pbauto_{market}")
    fres = {}
    if auto_f:
        with st.spinner("Fetching quarterly fundamentals..."):
            for x in syms[:30]:
                fres[x] = F.evaluate(fund_cached(x + mk["suffix"]), mk["min_mcap"], mk["mcap_div"])
        if len(syms) > 30:
            st.caption("Fundamentals were fetched for the first 30 symbols only.")
    tbl0 = pd.DataFrame({"Symbol": syms, "Catalyst": ["CANSLIM" if (x in canslim or fres.get(x, {}).get("result") == "PASS") else poolmap.get(x, "None") for x in syms],
                         "FII/DII up": [x in canslim for x in syms], "SME": False,
                         "Entry price": np.nan, "Entry date": pd.to_datetime(pd.Series([pd.NaT] * len(syms)))})
    ed = st.data_editor(
        tbl0, hide_index=True, disabled=["Symbol"], key=f"pbed_{market}_{'|'.join(syms)}_{len(poolmap)}_{len(canslim)}_{sum(v['result'] == 'PASS' for v in fres.values())}",
        column_config={
            "Catalyst": st.column_config.SelectboxColumn(
                options=["None", "CANSLIM", "PEAD", "Demerger / spin-off", "Bulk / block deal"]),
            "FII/DII up": st.column_config.CheckboxColumn(help="Tick if FII or DII holding rose last quarter (check on Screener.in or NSE)"),
            "SME": st.column_config.CheckboxColumn(help="NSE SME / low-trade-count stock: capped at 5%"),
            "Entry price": st.column_config.NumberColumn(format="%.2f", min_value=0.0,
                                                          help="Fill in if you already hold it"),
            "Entry date": st.column_config.DateColumn(help="Fill in if you already hold it")})
    st.caption(f"Market regime cap: {risk_cap}% (risk used {use_risk}%). Fill 'Entry price' and 'Entry date' for stocks "
               "you already own to see which exit rules have fired.")

    results, summary = [], []
    for _, r in ed.iterrows():
        sym = r["Symbol"]
        try:
            df = get_history(sym + mk["suffix"])
            if len(df) < 70:
                raise ValueError("needs 70+ sessions of history")
            scan = E.playbook_scan(df, mk["div"])
        except Exception as e:
            summary.append({"Symbol": sym, "Status": f"No data ({e})"})
            continue
        sme = bool(r["SME"])
        cat = r["Catalyst"] or "None"
        status, notes = E.playbook_verdict(scan, min_to_pb, sme, cat, risk_cap)
        if scan["new_listing"]:
            notes.append(f"Only {scan['sessions']} sessions of history: possible spin-off or new listing. "
                         "Confirm it is a genuine demerger before using that catalyst.")
        plan = E.playbook_plan(df, scan, total_equity, use_risk, max_stop, sleeve_cap, pos_cap_pct, sme, horizon, cash_left)
        results.append((sym, df, scan, status, notes, plan, r))
        summary.append({"Symbol": sym, "Status": status, "Close": round(scan["close"], 2),
                        "Pivot": round(scan["pivot"], 2), "Vs pivot %": round(scan["ext_pct"], 1),
                        "Avg entry": plan["avg_entry"], "Stop": plan["stop"], "Stop %": plan["stop_pct"],
                        "Shares": plan["shares"], "% of sleeve": plan["value_pct_sleeve"], "Limited by": plan["limit"], "Catalyst": cat})
    if summary:
        st.subheader("Summary")
        show_df(pd.DataFrame(summary), width="stretch", hide_index=True)

    for sym, df, scan, status, notes, plan, r in results:
        icon = "🟢" if status.startswith("ENTRY") else ("🟠" if status.startswith(("SETUP", "TECHNICAL", "WATCH", "EXTENDED")) else "🔴")
        with st.expander(f"{icon} {sym}: {status}", expanded=len(results) == 1):
            tr, ls = scan["today"], scan["leader"]
            st.markdown(
                f"**Gates:** regime {'✅' if risk_cap > 0 else '❌ 0% risk'} | "
                f"trend (close > 50-DMA) {'✅' if scan['trend_ok'] else '❌'} | "
                f"50 > 200-DMA {'✅' if ls else ('—' if ls is None else '❌')} | "
                f"liquidity {cur}{scan['turnover']:,.1f} {unit} {'✅' if scan['turnover'] >= min_to_pb else '❌'} | "
                f"volume dry-up base {'✅' if scan['tight'] else '❌'} | "
                f"within 15% of 52-wk high {'✅' if scan['near_high'] else '❌'} | catalyst {r['Catalyst']}")
            for n_ in notes:
                st.write("• " + n_)
            st.write(f"Today: RVOL {tr['rvol']:.1f}x, CLV {tr['clv']:.2f}, "
                     f"change {tr['ret']:+.1f}%, {scan['ext_pct']:+.1f}% vs pivot {cur}{scan['pivot']:,.2f}.")

            st.markdown("**CANSLIM checklist**")
            mm = st.session_state.get(MKEY)
            rs_txt = ad_txt = "load a scan (Overview / RS Leaders)"
            rs_ok = ad_ok = None
            if mm is not None and sym in set(mm["symbol"]):
                mr = mm[mm["symbol"] == sym].iloc[0]
                rs_ok, ad_ok = int(mr["rs_rating"]) >= 80, mr["acc_dist"] in ("A", "B")
                rs_txt, ad_txt = f"RS rating {int(mr['rs_rating'])}", f"Acc/Dist grade {mr['acc_dist']}"
            fund = market.startswith("India")
            in_l = sym in canslim

            def mark(ok):
                return "✅" if ok else ("—" if ok is None else "❌")

            def pct(v):
                return "n/a" if v is None else f"{v:+.0f}%"
            ev = fres.get(sym)
            if in_l:
                c_txt = "✅ passes your Screener.in query"
                a_txt = "✅ ROE > 17 (query); 3-year CAGR needs the extra query line"
            elif ev:
                tt = ev["tests"]
                c_txt = (f"{mark(tt['eps'])} EPS {pct(ev['eps_pct'])} | {mark(tt['sales'])} sales {pct(ev['sales_pct'])} | "
                         f"{mark(tt['profit_qoq'])} profit up QoQ" + (f"  ({ev['note']})" if ev["note"] else ""))
                a_txt = (f"{mark(tt['roe'])} ROE {'n/a' if ev['roe'] is None else format(ev['roe'], '.1f') + '%'}; "
                         f"3-year profit CAGR: check manually")
            else:
                c_txt = a_txt = "— turn on the automatic fundamentals check, or import a Screener.in list"
            cl = pd.DataFrame([
                ["C", "Quarterly EPS >= +25% YoY, sales >= +20% YoY, profit up QoQ", c_txt],
                ["A", "ROE > 17%, 3-year profit CAGR > 20%", a_txt],
                ["N", "Within 15% of the 52-week high and above the 50-DMA",
                 mark(scan["near_high"] and scan["trend_ok"])],
                ["S", "Volume dry-up base, then a volume expansion",
                 f"{mark(scan['tight'])} dry-up base; today RVOL {tr['rvol']:.1f}x"],
                ["L", "Market leader: RS rating >= 80", f"{mark(rs_ok)} {rs_txt}"],
                ["I", "FII/DII holding rising, Acc/Dist grade A or B",
                 f"{mark(True) if (in_l or r['FII/DII up']) else '—'} FII/DII holding rising "
                 f"({'ticked' if r['FII/DII up'] else 'tick it in the table once checked'}); {mark(ad_ok)} {ad_txt}"],
                ["M", "Market direction supports buying",
                 f"{mark(risk_cap > 0)} {mstate} (risk cap {risk_cap}%)"]],
                columns=["", "Test", "Status"])
            show_df(cl, width="stretch", hide_index=True)

            st.markdown("**Entry plan (3 tranches)**")
            tdf = pd.DataFrame(plan["tranches"], columns=["Tranche", "% of position", "Shares",
                                                           f"Ref. price ({cur})", "Condition"])
            show_df(tdf, width="stretch", hide_index=True)
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Avg entry", f"{cur}{plan['avg_entry']:,.2f}")
            m2.metric("Hard stop", f"{cur}{plan['stop']:,.2f}", f"-{plan['stop_pct']}%", delta_color="inverse")
            m3.metric("Position", f"{plan['shares']} sh", f"{plan['value_pct_sleeve']}% of sleeve; limit: {plan['limit']}",
                      delta_color="off")
            m4.metric("Risk if stopped", f"{cur}{plan['risk_rs']:,}", f"{plan['risk_pct_equity']}% of equity (max {use_risk}%)", delta_color="off")

            st.markdown("**Exit rules (4 layers)**")
            cl_now = tr["rvol"] >= 3.5 and tr["clv"] <= -0.5
            exits = pd.DataFrame([
                ["1. Hard stop / failed breakout",
                 f"Exit at {cur}{plan['stop']:,.2f} (-{plan['stop_pct']}% or below the base low). Also exit if a "
                 f"high-volume breakout closes back below the pivot {cur}{scan['pivot']:,.2f} within 3-5 sessions."],
                ["2. Partial profit lock",
                 f"At +20% ({cur}{plan['t20']:,.2f}) sell 1/3 and move the stop on the other 2/3 to breakeven "
                 f"({cur}{plan['breakeven']:,.2f}). +25% is {cur}{plan['t25']:,.2f}. Exception: if +20% arrives within "
                 "3 weeks of breakout, hold full size for 8 weeks."],
                ["3. Trend trail",
                 f"Exit on a close below the {plan['trail_primary_name']} ({cur}{plan['trail_primary']:,.2f}) on heavy "
                 f"selling volume (>= {E.HEAVY_SELL}x average). Wider option: {plan['trail_wide_name']} "
                 f"({'n/a, needs 100 sessions' if plan['trail_wide'] is None else cur + format(plan['trail_wide'], ',.2f')})."],
                ["4. Fundamental / climax",
                 "Exit if quarterly profit falls below the previous quarter, or a bulk/block-deal thesis reverses "
                 "(check manually). Climax: RVOL >= 3.5x with CLV <= -0.50. "
                 f"Today: {'CLIMAX WARNING' if cl_now else 'not triggered'}."]],
                columns=["Layer", "Rule and current level"])
            show_df(exits, width="stretch", hide_index=True)

            ep, edt = r["Entry price"], r["Entry date"]
            if pd.notna(ep) and pd.notna(edt) and ep > 0:
                ex = E.exit_status(df, float(ep), edt, scan["pivot"], plan["stop"], horizon)
                if ex:
                    st.markdown(f"**Your position:** {ex['pnl']:+.1f}% after {ex['sessions']} sessions")
                    (st.error if ex["action"].startswith("EXIT") else st.success)(ex["action"])
                    for e_ in ex["events"]:
                        st.caption(e_)

            fig = candle_chart(df.tail(250), sym)
            fig.add_trace(go.Scatter(x=df.tail(250).index, y=df["Close"].ewm(span=21, adjust=False).mean().tail(250),
                                     name="21 EMA", line=dict(width=1, color="#ec4899")), row=1, col=1)
            for y, lab, colr in ((scan["pivot"], "pivot", "#6b7280"), (plan["stop"], "stop", "#dc2626"),
                                 (plan["t20"], "+20%", "#16a34a")):
                fig.add_hline(y=y, line_dash="dot", line_color=colr, annotation_text=lab, row=1, col=1)
            st.plotly_chart(fig, width="stretch", key=f"pbchart_{market}_{sym}")

elif page == "Positions":
    hdr(f"Positions & Allocation: {market}")
    if not unlocked:
        st.warning(f"Research mode ({mstate}): no new trades. Use this page to review stops and exits on what you already hold.")
    st.caption("Enter what you hold, one row per stock, with each tranche fill. Everything is checked against the "
               "playbook: position caps, risk per trade, the cash buffer and the 4-layer exit rules. Streamlit Cloud "
               "does not keep files, so download your positions CSV and reload it next time.")
    pcols = ["Symbol", "SME", "Horizon", "Entry date", "T1 shares", "T1 price", "T2 shares", "T2 price",
             "T3 shares", "T3 price", "Stop", "Pivot"]
    pkey, vkey, okey = f"pos::{market}", f"posver::{market}", f"pos_out::{market}"

    def empty_pos():
        d = {"Symbol": pd.Series(dtype=str), "SME": pd.Series(dtype=bool), "Horizon": pd.Series(dtype=str),
             "Entry date": pd.Series(dtype="datetime64[ns]")}
        d.update({c: pd.Series(dtype=float) for c in pcols[4:]})
        return pd.DataFrame(d)

    upp = st.file_uploader("Load saved positions (CSV)", type="csv", key=f"posup_{market}")
    if upp is not None and st.session_state.get(f"posupid::{market}") != (upp.name, upp.size):
        d = pd.read_csv(upp)
        for c in pcols:
            if c not in d:
                d[c] = np.nan
        d["Entry date"] = pd.to_datetime(d["Entry date"], errors="coerce")
        d["SME"] = d["SME"].fillna(False).astype(bool)
        st.session_state[pkey] = d[pcols]
        st.session_state[vkey] = st.session_state.get(vkey, 0) + 1
        st.session_state[f"posupid::{market}"] = (upp.name, upp.size)
    base = st.session_state.get(pkey)
    if base is None:
        saved_p = [p for p in db["positions"] if p.get("market") == market]
        if saved_p:
            base = pd.DataFrame(saved_p).reindex(columns=pcols)
            base["Entry date"] = pd.to_datetime(base["Entry date"], errors="coerce")
            base["SME"] = base["SME"].fillna(False).astype(bool)
        else:
            base = empty_pos()
    edp = st.data_editor(
        base, num_rows="dynamic", hide_index=True, key=f"posed_{market}_{st.session_state.get(vkey, 0)}",
        column_config={
            "Horizon": st.column_config.SelectboxColumn(options=["Swing", "Compounder"], default="Swing"),
            "SME": st.column_config.CheckboxColumn(default=False),
            "Entry date": st.column_config.DateColumn(help="Date of the first fill"),
            "Stop": st.column_config.NumberColumn(help="Your stop price. Blank = entry less your max-stop %"),
            "Pivot": st.column_config.NumberColumn(help="Breakout pivot, used for the failed-breakout rule. Optional")})
    _cur = json.loads(edp.dropna(subset=["Symbol"]).to_json(orient="records", date_format="iso"))
    _new = [p for p in db["positions"] if p.get("market") != market] + [dict(r, market=market) for r in _cur]
    if _new != db["positions"]:
        db["positions"] = _new
        db_save()
    num = lambda v: 0.0 if pd.isna(v) else float(v)

    rows, details, total_cost, total_risk = [], [], 0.0, 0.0
    for _, r in edp.dropna(subset=["Symbol"]).iterrows():
        sym = str(r["Symbol"]).strip().upper()
        sym = sym.replace(mk["suffix"], "") if mk["suffix"] else sym.replace(".", "-")
        sh = [num(r["T1 shares"]), num(r["T2 shares"]), num(r["T3 shares"])]
        px = [num(r["T1 price"]), num(r["T2 price"]), num(r["T3 price"])]
        qty = sum(sh)
        if not sym or qty <= 0:
            continue
        cost = sum(a * b for a, b in zip(sh, px))
        avg = cost / qty
        try:
            df = get_history(sym + mk["suffix"])
            last = float(df["Close"].iloc[-1])
        except Exception as e:
            rows.append({"Symbol": sym, "Shares": qty, "Action": f"No data ({e})"})
            total_cost += cost
            continue
        stop = num(r["Stop"]) or avg * (1 - max_stop / 100)
        piv = r["Pivot"] if pd.notna(r["Pivot"]) and r["Pivot"] > 0 else None
        horizon_p = r["Horizon"] if isinstance(r["Horizon"], str) and r["Horizon"] else "Swing"
        try:
            ev = F.evaluate(fund_cached(sym + mk["suffix"]), mk["min_mcap"], mk["mcap_div"])
            earn_down = ev["tests"]["profit_qoq"] is False
        except Exception:
            earn_down = None
        ex = None
        if pd.notna(r["Entry date"]):
            ex = E.exit_status(df, avg, r["Entry date"], piv, stop, horizon_p, earn_down)
        value = qty * last
        risk_rs = max(avg - stop, 0.0) * qty
        cap = 5.0 if (pd.notna(r["SME"]) and bool(r["SME"])) else float(pos_cap_pct)
        pct_sleeve = value / sleeve_cap * 100 if sleeve_cap else 0.0
        risk_pct = risk_rs / total_equity * 100
        flags = []
        if pct_sleeve > cap:
            flags.append(f"over {cap:g}% cap")
        if risk_pct > 1.5:
            flags.append("risk > 1.5% of equity")
        if stop >= avg:
            flags.append("stop at/above entry: profit locked")
        total_cost += cost
        total_risk += risk_rs
        rows.append({"Symbol": sym, "Shares": qty, "Avg entry": round(avg, 2), "Last": round(last, 2),
                     "P&L %": round((last / avg - 1) * 100, 1), f"Value ({cur})": round(value),
                     "% of sleeve": round(pct_sleeve, 1), "Stop": round(stop, 2),
                     "Risk % equity": round(risk_pct, 2),
                     "Action": ex["action"] if ex else "Add an entry date to check the exit rules",
                     "Flags": ", ".join(flags)})
        if ex:
            details.append((sym, ex))
    st.session_state[okey] = total_cost

    st.subheader("Allocation")
    left = deployable - total_cost
    a1, a2, a3, a4, a5 = st.columns(5)
    a1.metric("Long-term core", f"{cur}{total_equity - sleeve_cap:,.0f}", f"{100 - sleeve_pct}% (playbook 60-70%)", delta_color="off")
    a2.metric("Active sleeve", f"{cur}{sleeve_cap:,.0f}", f"{sleeve_pct}% (playbook 30-40%)", delta_color="off")
    a3.metric("Deployable (after buffer)", f"{cur}{deployable:,.0f}", f"{buffer_pct}% held as cash", delta_color="off")
    a4.metric("Deployed (cost)", f"{cur}{total_cost:,.0f}")
    a5.metric("Left to deploy", f"{cur}{left:,.0f}")
    st.progress(min(total_cost / deployable, 1.0) if deployable else 0.0,
                text=f"{total_cost / deployable * 100:.0f}% of deployable cash used" if deployable else "No deployable cash")
    if left < 0:
        st.error(f"Over-deployed by {cur}{-left:,.0f}: you have eaten into the cash buffer.")
    if not 30 <= sleeve_pct <= 40 or not 25 <= buffer_pct <= 35:
        st.caption("Your sleeve or buffer sits outside the playbook ranges (sleeve 30-40%, buffer 25-35%).")
    if rows:
        st.subheader("Holdings")
        show_df(pd.DataFrame(rows), width="stretch", hide_index=True)
        st.write(f"**Open risk to stops:** {cur}{total_risk:,.0f} = {total_risk / total_equity * 100:.2f}% of total equity "
                 f"across {len(rows)} positions.")
        for sym, ex in details:
            with st.expander(f"{sym}: {ex['action']}"):
                st.write(f"{ex['pnl']:+.1f}% after {ex['sessions']} sessions; "
                         f"+20% reached: {'yes' if ex['reached20'] else 'no'}.")
                for e_ in ex["events"]:
                    st.caption(e_)
        out = edp.copy()
        st.download_button("Download positions CSV", out.to_csv(index=False), f"positions_{market[:2].lower()}.csv")
    else:
        st.info("No holdings entered yet. Add a row above (shares and price for each tranche you have filled).")

else:
    hdr(f"Stock Evaluation: {market}")
    rec_m = [r["symbol"] for r in db["recent"] if r["market"] == market][:10]
    if rec_m:
        st.caption("Recently viewed")
        for cc, s_ in zip(st.columns(len(rec_m)), rec_m):
            cc.button(s_, key=f"chip_{market}_{s_}",
                      on_click=lambda s_=s_: st.session_state.update({f"sym_{market}": s_}))
    raw_sym = st.text_input("Symbol", mk["default_symbol"], key=f"sym_{market}").strip().upper()
    sym = raw_sym.replace(mk["suffix"], "") if mk["suffix"] else raw_sym.replace(".", "-")
    df = bench_s = None
    if sym:
        try:
            df = get_history(sym + mk["suffix"], "5y")
            bench_s = get_history(mk["bench"], "5y")["Close"]
        except Exception as e:
            st.error(f"No data for {sym}{mk['suffix']} ({e}).")
        if df is not None and len(df) < 70:
            st.warning("Not enough price history for this stock (needs at least 70 sessions).")
            df = None
    if df is not None:
        if ST.add_recent(db, market, sym):
            db_save()
        row = None
        try:
            row = E.analyze(sym, df, bench_s, mk["div"])
        except Exception:
            row = None
        with st.spinner("Loading company data..."):
            fin = fin_cached(sym + mk["suffix"])
            try:
                ev = fund_eval(sym)
                fnd = fund_cached(sym + mk["suffix"])
            except Exception:
                ev, fnd = None, {}
        info = fin["info"]
        name = info.get("longName") or info.get("shortName") or sym
        m = st.session_state.get(MKEY)
        rs_r = grp = industry = None
        if row is not None and m is not None:
            if sym in set(m["symbol"]):
                mr = m[m["symbol"] == sym].iloc[0]
                rs_r, industry = int(mr["rs_rating"]), mr["industry"]
            else:
                rs_r = SV.rs_rating_from_scan(m, row["rs_score"])
            grp = SV.group_rank(m, industry) if industry else None
        eps_r = SV.eps_rating(ev["eps_pct"], fnd.get("np_qoq")) if ev else None
        demand = SV.demand_grade(row["ad_ratio"]) if row is not None else None
        grp_pct = round(100 * (1 - (grp[0] - 1) / grp[1])) if grp else None
        letter, score = SV.overall_score([eps_r, rs_r, SV.GRADE_SCORE.get(demand), grp_pct])
        price, prev = float(df["Close"].iloc[-1]), float(df["Close"].iloc[-2])
        vol, pvol = float(df["Volume"].iloc[-1]), float(df["Volume"].iloc[-2])

        wl_on = any(w["market"] == market and w["symbol"] == sym for w in db["watchlist"])
        if wl_on:
            st.caption("⭐ On your watchlist")
        else:
            st.button("⭐ Add to watchlist", key=f"wl_{market}_{sym}", on_click=_add_wl, args=(sym,))
        t_eval, t_sum, t_fin, t_chk, t_rel, t_news = st.tabs(
            ["Evaluation", "Summary", "Financials", "Checklist & position size", "Related", "News"])

        with t_eval:
            st.markdown(SV.header_html(htmllib.escape(name), price, price - prev, (price / prev - 1) * 100, vol,
                                       (vol / pvol - 1) * 100 if pvol else 0.0, cur), unsafe_allow_html=True)
            if letter:
                bcol = {"A": "#16a34a", "B": "#4f46e5", "C": "#f59e0b", "D": "#f97316", "E": "#dc2626"}[letter]
                blurb = htmllib.escape((info.get("longBusinessSummary") or "")[:230])
                st.markdown(f'<div class="score-row"><div class="score-badge" style="background:{bcol}">{letter}</div>'
                            f'<div class="score-text"><b>Overall score {letter}</b> ({score}/100): this app\'s own blend of the '
                            f'four ratings below. {blurb}{"..." if len(info.get("longBusinessSummary") or "") > 230 else ""}</div></div>',
                            unsafe_allow_html=True)
            st.markdown(SV.rating_cards_html([
                dict(label="Earnings strength", word=SV.word_numeric(eps_r), text="n/a" if eps_r is None else str(eps_r), pct=eps_r),
                dict(label="Price strength (RS rating)", word=SV.word_numeric(rs_r), text="n/a" if rs_r is None else str(rs_r), pct=rs_r),
                dict(label="Buyer demand", word=SV.word_grade(demand), text=demand or "n/a", pct=SV.GRADE_SCORE.get(demand)),
                dict(label="Industry group rank", word=SV.word_group(grp), text=f"{grp[0]} of {grp[1]}" if grp else "n/a", pct=grp_pct)]),
                unsafe_allow_html=True)
            if m is None:
                st.info("Price strength and industry group rank compare this stock with the others in your list, so they need a scan.")
                if st.button("Load ratings (scans the universe)", key="sx_load"):
                    get_metrics()
                    st.rerun()
            c1, c2, c3, c4 = st.columns(4)
            pal = c1.selectbox("Colours", list(SV.PALETTES), key="sx_pal")
            kind = c2.radio("Chart", ["Bars", "Candles"], horizontal=True, key="sx_kind")
            freq = c3.radio("Period", ["Daily", "Weekly"], horizontal=True, key="sx_freq")
            rng = c4.select_slider("Range", ["3M", "6M", "1Y", "2Y", "5Y"], value="1Y", key="sx_rng")
            o1, o2, o3 = st.columns(3)
            logx = o1.checkbox("Log scale: price", False, key="sx_log")
            logv = o1.checkbox("Log scale: volume", True, key="sx_logv")
            show_idx = o2.checkbox(f"Overlay {mk['bench_name']}", True, key="sx_idx")
            show_rs = o2.checkbox("RS line", True, key="sx_rs")
            plab = o3.checkbox("Label price highs and lows", True, key="sx_plab")
            vlab = o3.checkbox("Label peak volume", True, key="sx_vlab")
            o4, o5 = st.columns(2)
            ema21 = o4.checkbox("21-day EMA", False, key="sx_ema")
            show_pv = o5.checkbox("Show pivot (buy point)", False, key="sx_pivot")
            pivot_v = None
            if show_pv and len(df) >= 70:
                try:
                    pivot_v = E.playbook_scan(df, mk["div"])["pivot"]
                except Exception:
                    pivot_v = None
            fig = EV.build_chart(df, bench_s, symbol=sym, weekly=(freq == "Weekly"), chart_type="Candles" if kind == "Candles" else "OHLC bars",
                                 scheme=SV.PALETTES[pal], log_price=logx, log_volume=logv, show_bench=show_idx,
                                 bench_name=mk["bench_name"], show_rs=show_rs, rs_rating=rs_r, price_labels=plab,
                                 vol_labels=vlab, show_ema21=ema21, pivot=pivot_v,
                                 months={"3M": 3, "6M": 6, "1Y": 12, "2Y": 24, "5Y": 60}[rng])
            st.plotly_chart(fig, width="stretch", config=EV.CHART_CONFIG, theme=None, key=f"sx_chart_{market}_{sym}_{freq}")
            st.caption("Drag to pan, scroll to zoom, double-click to reset; the 1M to All buttons above the chart change the window. "
                       "Red line: 50-day average (10-week in weekly view). Gold line: 200-day average (40-week). Grey line: the index, "
                       "scaled to start at the stock's price. Blue line near the bottom: the RS line (stock divided by index); rising means "
                       "the stock is beating the market. Volume is on a log scale by default so quiet days stay visible; bars follow the "
                       "price colours, the red line under them is the average volume, and the labels mark the biggest volume days "
                       "(4.13M = 4.13 million shares). The black tags on the right show the last price and last volume. Numbers on the "
                       "price panel are swing highs and lows.")

        with t_sum:
            st.subheader("Key facts")
            hi52, lo52 = float(df["Close"].tail(252).max()), float(df["Close"].tail(252).min())
            st.progress(min(1.0, max(0.0, (price - lo52) / (hi52 - lo52))) if hi52 > lo52 else 0.0,
                        text=f"52-week range: {cur}{lo52:,.1f}  to  {cur}{hi52:,.1f}  (price {cur}{price:,.1f})")

            def ret(n):
                return f"{(price / float(df['Close'].iloc[-1 - n]) - 1) * 100:+.1f}%" if len(df) > n else "n/a"
            r1, r2, r3, r4, r5, r6 = st.columns(6)
            for col, lab, n_ in ((r1, "1 day", 1), (r2, "1 week", 5), (r3, "1 month", 21), (r4, "3 months", 63),
                                 (r5, "6 months", 126), (r6, "1 year", 252)):
                col.metric(lab, ret(n_))

            def pct_(v_):
                return "n/a" if v_ is None else f"{v_ * 100:.1f}%"

            def num_(v_, f_=".2f"):
                return "n/a" if v_ is None else format(v_, f_)
            mc = info.get("marketCap")
            facts = [("Sector / industry", f"{info.get('sector') or 'n/a'} / {info.get('industry') or 'n/a'}"),
                     ("Market cap", "n/a" if mc is None else f"{cur}{mc / mk['mcap_div']:,.0f} {unit}"),
                     ("Average volume", "n/a" if not info.get("averageVolume") else f"{info['averageVolume']:,.0f}"),
                     ("Traded value (50-day average)", f"{cur}{row['turnover']} {unit}" if row is not None else "n/a"),
                     ("P/E (trailing)", num_(info.get("trailingPE"), ".1f")), ("P/B", num_(info.get("priceToBook"), ".1f")),
                     ("Return on equity", pct_(info.get("returnOnEquity"))), ("Profit margin", pct_(info.get("profitMargins"))),
                     ("Debt to equity", num_(info.get("debtToEquity"), ".0f")), ("Beta", num_(info.get("beta"))),
                     ("Dividend yield", "n/a" if info.get("dividendYield") is None else f"{info['dividendYield']:.2f}%"),
                     ("Held by institutions", pct_(info.get("heldPercentInstitutions"))),
                     ("Trend", ("above" if price > float(df["Close"].rolling(50).mean().iloc[-1]) else "below") + " the 50-day average"),
                     ("Off 52-week high", f"{row['off_high']}%" if row is not None else "n/a")]
            show_df(pd.DataFrame(facts, columns=["Item", "Value"]), width="stretch", hide_index=True)
            if info.get("longBusinessSummary"):
                with st.expander("About the company"):
                    st.write(info["longBusinessSummary"])
                    if info.get("website"):
                        st.markdown(f"[{info['website']}]({info['website']})")

        with t_fin:
            def fin_view(tbl, lag, qoq):
                g = F.add_growth(tbl, lag, qoq)
                for c_ in ("Sales", "Net profit"):
                    if c_ in g:
                        g[c_] = g[c_] / mk["mcap_div"]
                order = [c_ for base_ in ("Sales", "Net profit", "EPS") for c_ in
                         (base_, f"{base_} YoY %", f"{base_} QoQ %") if c_ in g.columns]
                out = g[order].round(1)
                out.index = [d_.strftime("%b %Y") for d_ in out.index]
                return out.rename(columns={"Sales": f"Sales ({cur}{unit})", "Net profit": f"Net profit ({cur}{unit})"}), g
            for title_, key_, lag_, q_ in (("Quarterly results", "quarterly", 4, True), ("Annual results", "annual", 1, False)):
                st.subheader(title_)
                tbl = fin.get(key_)
                if tbl is None or tbl.empty:
                    st.info("Yahoo Finance returned no data for this stock. Check Screener.in for full results.")
                    continue
                view, graw = fin_view(tbl, lag_, q_)
                show_df(view, width="stretch")
                if len(tbl) < lag_ + 1:
                    st.caption(f"Yahoo returned only {len(tbl)} periods, so year-on-year growth cannot be shown for all rows.")
                bars = graw.iloc[::-1]
                figf = go.Figure()
                for c_, colr_ in (("Sales", "#2563eb"), ("Net profit", "#d946ef")):
                    if c_ in bars:
                        figf.add_trace(go.Bar(x=[d_.strftime("%b %Y") for d_ in bars.index], y=bars[c_], name=c_, marker_color=colr_))
                figf.update_layout(height=300, barmode="group", margin=dict(l=10, r=10, t=10, b=10), legend=dict(orientation="h"))
                st.plotly_chart(figf, width="stretch", key=f"sx_fin_{key_}_{sym}")
            st.caption("Yahoo Finance data for Indian companies is often partial and can be restated. Use Screener.in to confirm.")

        with t_chk:
            st.subheader("CANSLIM checklist")
            tt = ev["tests"] if ev else {}

            def mk_(ok):
                return "✅" if ok else ("—" if ok is None else "❌")
            def pc_(v_):
                return "n/a" if v_ is None else f"{v_:+.0f}%"
            ck_rows = [
                ["C", "Quarterly EPS +25% and sales +20% year on year, profit up on the quarter",
                 f"{mk_(tt.get('eps'))} EPS {pc_(ev['eps_pct']) if ev else 'n/a'} | {mk_(tt.get('sales'))} sales "
                 f"{pc_(ev['sales_pct']) if ev else 'n/a'} | {mk_(tt.get('profit_qoq'))} profit up on the quarter"],
                ["A", "ROE above 17%", f"{mk_(tt.get('roe'))} ROE {'n/a' if not ev or ev['roe'] is None else format(ev['roe'], '.1f') + '%'}"],
                ["N", "Within 15% of the 52-week high and above the 50-day average",
                 mk_(row is not None and row["off_high"] <= 15 and row["above50"])],
                ["S", "Volume dry-up in the base, then a volume surge",
                 f"{mk_(row is not None and row['dry_days'] >= 2)} dry-up days {row['dry_days'] if row is not None else 'n/a'}; "
                 f"volume {row['rvol'] if row is not None else 'n/a'}x its 50-day average"],
                ["L", "Market leader: RS rating of 80 or more", f"{mk_(None if rs_r is None else rs_r >= 80)} RS rating {rs_r if rs_r is not None else 'load a scan'}"],
                ["I", "Big investors buying: buyer demand B- or better; FII/DII holding rising (check by hand)",
                 f"{mk_(None if demand is None else demand[0] in 'AB')} buyer demand {demand or 'n/a'}"],
                ["M", "The market is in an uptrend", f"{mk_(mstate == MH.CONF)} {mstate}"]]
            show_df(pd.DataFrame(ck_rows, columns=["", "Test", "Status"]), width="stretch", hide_index=True)
            st.subheader("Playbook check")
            if row is not None:
                sc = E.playbook_scan(df, mk["div"])
                stt, notes = E.playbook_verdict(sc, mk["min_to"], False, "CANSLIM" if ev and ev["result"] == "PASS" else "None", risk_cap)
                (st.success if stt.startswith("ENTRY") else st.info)(stt)
                for n_ in notes:
                    st.write("• " + n_)
                tr = sc["today"]
                st.write(f"Today: volume {tr['rvol']:.1f}x its 50-day average, CLV {tr['clv']:.2f}, {sc['ext_pct']:+.1f}% versus the pivot "
                         f"{cur}{sc['pivot']:,.2f}. Patterns: {row['patterns'] or 'none detected'}.")
                st.subheader("Position size")
                pivot = row["pivot"] if not np.isnan(row["pivot"]) else df["High"].iloc[-21:-1].max()
                entry = max(row["close"], pivot * 1.001) if row["close"] > pivot else pivot * 1.001
                p = E.size_plan(entry, row["low10"] * 0.995, total_equity, use_risk, max_stop, pos_value_cap)
                ext = (row["close"] / pivot - 1) * 100
                st.write(f"Pivot {cur}{pivot:,.2f} ({'above' if ext > 0 else 'below'} by {abs(ext):.1f}%). "
                         f"Risk used: **{use_risk}%** of total equity {cur}{total_equity:,} (market risk cap: {risk_cap}%).")
                if not unlocked:
                    st.warning("Research mode: no new trades, so the position size is 0 until the market is in a confirmed uptrend.")
                if ext > 5:
                    st.warning("Price is more than 5% above the pivot: extended, do not chase.")
                show_df(pd.DataFrame([p]).rename(columns={"stop_pct": "stop %", "risk_rs": f"risk {cur}",
                                                           "t2": "target 1:2", "t3": "target 1:3"}), width="stretch", hide_index=True)
            else:
                st.info("Not enough history (needs 130+ sessions) for the Playbook check.")

        with t_rel:
            if m is not None and industry:
                peers = m[m["industry"] == industry].sort_values("rs_rating", ascending=False)
                st.subheader(f"Other stocks in {industry}")
                show_df(peers[["symbol", "close", "rs_rating", "acc_dist", "ret_3m", "off_high", "pattern"]], width="stretch",
                        hide_index=True)
            elif m is not None:
                st.info("This stock is outside your scanned list, so its industry peers are not available.")
            else:
                st.info("Load a universe scan first (button on the Evaluation tab) to see industry peers.")

        with t_news:
            st.subheader(f"News: {name}")
            try:
                items_ = news_cached(f'"{name}" stock', REGION[market], 7)
            except Exception as e:
                items_ = []
                st.warning(f"Could not load news ({type(e).__name__}).")
            if not items_ and name != sym:
                try:
                    items_ = news_cached(f"{sym} stock", REGION[market], 7)
                except Exception:
                    items_ = []
            if items_:
                for it in items_[:15]:
                    s_ = NF.sentiment(it["title"])
                    st.markdown(f"- {'🟢' if s_ > 0 else '🔴' if s_ < 0 else '⚪'} [{it['title']}]({it['link']}) ({it['source']})")
                st.caption("Mood dots are a crude word count of each headline, not advice.")
            else:
                st.info("No recent headlines found.")
        st.caption("Ratings are this app's own approximations. MarketSmith also shows Estimates, Surveillance, Deals and guru ratings, "
                   "which need paid data and are not included.")
