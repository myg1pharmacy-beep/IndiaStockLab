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

st.set_page_config(page_title="NSE & US Market Lab", page_icon="📈", layout="wide")

UA = {"User-Agent": "Mozilla/5.0"}
NIFTY500_URL = "https://niftyindices.com/IndexConstituent/ind_nifty500list.csv"
SP500_URL = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"
NDX_URL = "https://en.wikipedia.org/wiki/Nasdaq-100"

MARKETS = {
    "India (NSE)": dict(
        bench="^NSEI", bench_name="Nifty 50", suffix=".NS", cur="₹", unit="Cr", div=1e7,
        min_to=5.0, min_mcap=200.0, mcap_div=1e7, mcap_unit="Cr", capital=1_000_000, cap_step=50_000, cap_min=10_000,
        indices={"Nifty 50": "^NSEI", "Nifty Bank": "^NSEBANK", "Nifty 500": "^CRSLDX"},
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
VOL_PROXY = {"^NSEI": "NIFTYBEES.NS", "^NSEBANK": "BANKBEES.NS",
             "^GSPC": "SPY", "^IXIC": "QQQ", "^DJI": "DIA"}


# ------------------------------ DATA --------------------------------
@st.cache_data(ttl=3600, show_spinner=False)
def get_history(ticker, period="2y"):
    df = E.flatten(yf.download(ticker, period=period, auto_adjust=True, progress=False))
    return df.dropna(subset=["Close"])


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
st.sidebar.title("📈 Market Lab")
if "page" not in st.session_state:
    st.session_state["page"] = "Overview"
market = st.sidebar.radio("Market", list(MARKETS), key="market",
                          on_change=lambda: st.session_state.update(page="Overview"))
mk = MARKETS[market]
cur, unit = mk["cur"], mk["unit"]
page = st.sidebar.radio("Page", ["Overview", "Market Direction", "RS Leaders", "Base Patterns",
                                 "Industry Groups", "CANSLIM Screen", "Playbook", "Stock Checkup"], key="page")
st.sidebar.markdown("---")
universe_name = (st.sidebar.selectbox("Universe to scan", mk["universes"])
                 if len(mk["universes"]) > 1 else mk["universes"][0])
capital = st.sidebar.number_input(f"Trading capital ({cur})", mk["cap_min"], 1_000_000_000,
                                  mk["capital"], step=mk["cap_step"], key=f"cap_{market}")
base_risk = st.sidebar.slider("Risk per trade (%)", 0.25, 2.0, 1.0, 0.25)
max_stop = st.sidebar.slider("Max stop-loss (%)", 3.0, 12.0, 7.5, 0.5)
scan_size = st.sidebar.slider("Stocks to scan", 100, 500, 500, 50, help="Lower = faster first load")
up = st.sidebar.file_uploader("Or upload your own universe (CSV: Symbol[, Industry])", type="csv")
if up is not None:
    st.session_state["uploaded_universe"] = pd.read_csv(up)
if st.sidebar.button("Refresh all data"):
    st.cache_data.clear()
    for k in [k for k in st.session_state if str(k).startswith("metrics::")]:
        st.session_state.pop(k)
    st.rerun()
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
    return idx, vol, E.regime(idx, vol, base_risk)


try:
    _, _, bench_reg = index_regime(mk["bench"])
except Exception as e:
    st.error(f"Could not load {mk['bench_name']} data from Yahoo Finance: {e}")
    st.stop()

colour = {"CONFIRMED UPTREND": "green", "UNDER PRESSURE": "orange"}.get(bench_reg["label"], "red")
st.markdown(f"**Market regime ({mk['bench_name']}, {bench_reg['date']}):** :{colour}[{bench_reg['label']}] "
            f"→ risk cap **{bench_reg['risk_pct']}%** per trade")
risk_cap = bench_reg["risk_pct"]
use_risk = min(base_risk, risk_cap)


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
    return dict(name=name, ticker=ticker, idx=idx, reg=reg, close=float(c.iloc[-1]),
                d1=chg(1), m1=chg(21), m3=chg(63),
                off_high=(1 - c.iloc[-1] / c.tail(252).max()) * 100,
                ftd=E.follow_through(idx), no_vol=vol is None)


def sparkline(idx, colour):
    d = idx.tail(150)
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=d.index, y=d["Close"], line=dict(color=colour, width=2), showlegend=False))
    fig.add_trace(go.Scatter(x=d.index, y=idx["Close"].rolling(50).mean().tail(150),
                             line=dict(color="#9ca3af", width=1, dash="dot"), showlegend=False))
    fig.update_layout(height=140, margin=dict(l=0, r=0, t=0, b=0),
                      xaxis=dict(visible=False), yaxis=dict(visible=False))
    return fig


if page == "Overview":
    st.header(f"Market Overview: {market}")
    sums = []
    for nm, tk in mk["indices"].items():
        try:
            sums.append(index_summary(nm, tk))
        except Exception as e:
            st.warning(f"Could not load {nm} ({tk}): {e}")
    if sums:
        up_n = sum(x["reg"]["label"] == "CONFIRMED UPTREND" for x in sums)
        down_n = sum(x["reg"]["label"].startswith("DOWNTREND") for x in sums)
        st.markdown(f"**{up_n} of {len(sums)} indices in confirmed uptrend, {down_n} in downtrend.** "
                    f"Trading risk cap follows {mk['bench_name']}: **{risk_cap}%**.")
        cols = st.columns(len(sums))
        for col, x in zip(cols, sums):
            reg = x["reg"]
            with col:
                st.markdown(f"#### {STATUS_ICON.get(reg['label'], '🔴')} {x['name']}")
                st.metric("Close", f"{x['close']:,.0f}", f"{x['d1']:+.2f}% today")
                st.plotly_chart(sparkline(x["idx"], STATUS_COLOR.get(reg["label"], "#dc2626")),
                                width="stretch", key=f"spark_{market}_{x['ticker']}")
                st.caption(f"**{reg['label']}**")
                st.caption(f"50 SMA {reg['sma50']:,.0f} ({'above' if reg['above50'] else 'below'}) | "
                           f"200 SMA {reg['sma200']:,.0f} ({'above' if reg['above200'] else 'below'})")
                dd = reg["dist_count"]
                st.caption(f"Distribution days (25): {dd if dd is not None else 'n/a'}")
                st.caption(f"Follow-through: {x['ftd']}")
        tbl = pd.DataFrame([{
            "Index": x["name"], "Status": f"{STATUS_ICON.get(x['reg']['label'], '🔴')} {x['reg']['label']}",
            "Close": round(x["close"], 1), "1D %": round(x["d1"], 2), "1M %": round(x["m1"], 1),
            "3M %": round(x["m3"], 1), "Off 52-wk high %": round(x["off_high"], 1),
            "vs 50 SMA": "Above" if x["reg"]["above50"] else "Below",
            "vs 200 SMA": "Above" if x["reg"]["above200"] else "Below",
            "Dist. days (25)": x["reg"]["dist_count"] if x["reg"]["dist_count"] is not None else "n/a",
            "Risk cap %": x["reg"]["risk_pct"], "Follow-through": x["ftd"]} for x in sums])
        st.subheader("All indices at a glance")
        st.dataframe(tbl, width="stretch", hide_index=True)
        if any(x["no_vol"] for x in sums):
            st.caption("Some indices have no usable volume on Yahoo, so distribution days show n/a for them.")
        st.caption("Distribution days use index volume, or a tracking ETF (e.g. SPY, QQQ, DIA, NIFTYBEES) when Yahoo "
                   "has none. Open 'Market Direction' for full charts and the follow-through detail.")

        st.subheader(f"Breadth ({universe_name} scan)")
        m = st.session_state.get(MKEY)
        if m is None and st.button("Load breadth data (scans the universe)", key="ov_breadth"):
            m = get_metrics()
        if m is not None:
            b1, b2, b3, b4 = st.columns(4)
            b1.metric("Above 50 DMA", f"{m['above50'].mean()*100:.0f}%")
            b2.metric("Above 200 DMA", f"{m['above200'].mean()*100:.0f}%")
            b3.metric("52-wk highs", int(m["new_high"].sum()))
            b4.metric("52-wk lows", int(m["new_low"].sum()))

elif page == "Market Direction":
    st.header(f"Market Direction: {market}")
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
    st.header(f"Relative Strength Leaders: {market}")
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
        st.dataframe(d, width="stretch", hide_index=True)
        st.download_button("Download CSV", d.to_csv(index=False), "rs_leaders.csv")

elif page == "Base Patterns":
    st.header(f"Base Pattern Scanner: {market}")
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
                plans.append(E.size_plan(entry, r["low10"] * 0.995, capital, use_risk, max_stop))
            pl = pd.DataFrame(plans, index=d.index).rename(columns={"entry": "entry_px"})
            d = pd.concat([d, pl], axis=1)
            d["status"] = np.where(d["pivot_dist"] > 0, "Above pivot", "Below pivot")
            cols = ["symbol", "industry", "pattern", "status", "rs_rating", "pivot", "pivot_dist", "base_depth",
                    "rvol", "dry_days", "clv", "entry_px", "stop", "stop_pct", "qty", "t2", "t3"]
            d = d.sort_values(["pivot_dist"], key=lambda s: s.abs())[cols]
            st.caption(f"Position sizes use risk {use_risk}% of {cur}{capital:,} "
                       f"(sidebar risk, capped by market regime), stop = contraction low capped at {max_stop}%. "
                       "Rule-based detection gives false positives. Eyeball every chart in Stock Checkup.")
            st.dataframe(d, width="stretch", hide_index=True)
            st.download_button("Download CSV", d.to_csv(index=False), "patterns.csv")

elif page == "Industry Groups":
    st.header(f"Industry Group Strength: {market}")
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
            st.dataframe(g, width="stretch", hide_index=True)
            pick = st.selectbox("Show members of", g["industry"])
            st.dataframe(m[m["industry"] == pick].sort_values("rs_rating", ascending=False)
                         [["symbol", "close", "rs_rating", "acc_dist", "ret_3m", "off_high", "pattern"]],
                         width="stretch", hide_index=True)

elif page == "CANSLIM Screen":
    st.header(f"CANSLIM Screen: {market}")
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
            st.dataframe(res, width="stretch", hide_index=True)
            st.download_button("Download CSV", res.to_csv(index=False), "canslim_screen.csv")
            send = passed + partial
            if send:
                st.button("Analyze passes and partials in the Playbook", key="cs_send",
                          on_click=lambda: st.session_state.update(
                              {f"pbs_{market}": ", ".join(send), "page": "Playbook"}))
            st.caption("Tests: EPS > prior-year quarter x1.25, sales > x1.20, net profit above the previous quarter, "
                       "ROE > 17, market cap above your minimum. Yahoo's Indian quarterly data is often partial, so "
                       "a missing value shows as a dash and is never counted as a pass. 'EPS proxied by net profit' "
                       "means Yahoo had no EPS line.")

elif page == "Playbook":
    st.header(f"Multi-Catalyst Playbook: {market}")
    st.caption("Regime and liquidity gate, trend floor, volume triggers, 3-tranche entries and the 4-layer exit system. "
               "Fundamental catalysts (CANSLIM, PEAD, demerger, bulk/block deals) can't be fetched, so tick them yourself "
               "in the table. Sizes use your sidebar capital as the active-sleeve capital.")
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
                st.button("Analyze these in the Playbook", key="scr_use",
                          on_click=lambda: st.session_state.update(
                              {f"pbs_{market}": ", ".join(sorted(canslim))}))
    else:
        st.info("The Screener.in CANSLIM filter is India-only. For US stocks, tick the catalyst yourself in the table.")
    txt = st.text_input("Stocks to analyze (comma or space separated)", mk["default_watch"], key=f"pbs_{market}")
    syms = []
    for t in txt.replace(",", " ").split():
        t = t.strip().upper()
        t = t.replace(mk["suffix"], "") if mk["suffix"] else t.replace(".", "-")
        if t and t not in syms:
            syms.append(t)
    o1, o2, o3 = st.columns(3)
    horizon = o1.radio("Trade horizon", ["Swing / PEAD (1-6 months)", "Compounder / demerger (6-18+ months)"])
    pos_cap = o2.slider("Max position size (% of capital)", 5, 25, 20)
    min_to_pb = o3.number_input(f"Min traded value ({cur} {unit})", 0.0, 5000.0, mk["min_to"], key=f"pbmin_{market}")
    if not syms:
        st.info("Enter at least one symbol.")
        st.stop()
    auto_f = st.checkbox("Check CANSLIM fundamentals automatically (Yahoo Finance data)", True, key=f"pbauto_{market}")
    fres = {}
    if auto_f:
        with st.spinner("Fetching quarterly fundamentals..."):
            for x in syms[:30]:
                fres[x] = F.evaluate(fund_cached(x + mk["suffix"]), mk["min_mcap"], mk["mcap_div"])
        if len(syms) > 30:
            st.caption("Fundamentals were fetched for the first 30 symbols only.")
    tbl0 = pd.DataFrame({"Symbol": syms, "Catalyst": ["CANSLIM" if (x in canslim or fres.get(x, {}).get("result") == "PASS") else "None" for x in syms],
                         "FII/DII up": [x in canslim for x in syms], "SME": False,
                         "Entry price": np.nan, "Entry date": pd.to_datetime(pd.Series([pd.NaT] * len(syms)))})
    ed = st.data_editor(
        tbl0, hide_index=True, disabled=["Symbol"], key=f"pbed_{market}_{'|'.join(syms)}_{len(canslim)}_{sum(v['result'] == 'PASS' for v in fres.values())}",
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
            if len(df) < 130:
                raise ValueError("needs 130+ sessions of history")
            scan = E.playbook_scan(df, mk["div"])
        except Exception as e:
            summary.append({"Symbol": sym, "Status": f"No data ({e})"})
            continue
        sme = bool(r["SME"])
        cat = r["Catalyst"] or "None"
        status, notes = E.playbook_verdict(scan, min_to_pb, sme, cat, risk_cap)
        plan = E.playbook_plan(df, scan, capital, use_risk, max_stop, pos_cap, sme, horizon)
        results.append((sym, df, scan, status, notes, plan, r))
        summary.append({"Symbol": sym, "Status": status, "Close": round(scan["close"], 2),
                        "Pivot": round(scan["pivot"], 2), "Vs pivot %": round(scan["ext_pct"], 1),
                        "Avg entry": plan["avg_entry"], "Stop": plan["stop"], "Stop %": plan["stop_pct"],
                        "Shares": plan["shares"], "Position %": plan["value_pct"], "Catalyst": cat})
    if summary:
        st.subheader("Summary")
        st.dataframe(pd.DataFrame(summary), width="stretch", hide_index=True)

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
                 f"{mark(risk_cap > 0)} {bench_reg['label']} (risk cap {risk_cap}%)"]],
                columns=["", "Test", "Status"])
            st.dataframe(cl, width="stretch", hide_index=True)

            st.markdown("**Entry plan (3 tranches)**")
            tdf = pd.DataFrame(plan["tranches"], columns=["Tranche", "% of position", "Shares",
                                                           f"Ref. price ({cur})", "Condition"])
            st.dataframe(tdf, width="stretch", hide_index=True)
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Avg entry", f"{cur}{plan['avg_entry']:,.2f}")
            m2.metric("Hard stop", f"{cur}{plan['stop']:,.2f}", f"-{plan['stop_pct']}%", delta_color="inverse")
            m3.metric("Position", f"{plan['shares']} sh", f"{plan['value_pct']}% of capital (cap {plan['cap_pct']}%)",
                      delta_color="off")
            m4.metric("Risk if stopped", f"{cur}{plan['risk_rs']:,}", f"{use_risk}% max", delta_color="off")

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
                 f"({cur}{plan['trail_wide']:,.2f})."],
                ["4. Fundamental / climax",
                 "Exit if quarterly profit falls below the previous quarter, or a bulk/block-deal thesis reverses "
                 "(check manually). Climax: RVOL >= 3.5x with CLV <= -0.50. "
                 f"Today: {'CLIMAX WARNING' if cl_now else 'not triggered'}."]],
                columns=["Layer", "Rule and current level"])
            st.dataframe(exits, width="stretch", hide_index=True)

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

else:
    st.header(f"Stock Checkup: {market}")
    raw_sym = st.text_input("Symbol", mk["default_symbol"], key=f"sym_{market}").strip().upper()
    sym = raw_sym.replace(mk["suffix"], "") if mk["suffix"] else raw_sym.replace(".", "-")
    if sym:
        df = row = None
        try:
            df = get_history(sym + mk["suffix"])
            bench_close = get_history(mk["bench"])["Close"]
            row = E.analyze(sym, df, bench_close, mk["div"])
        except Exception as e:
            st.error(f"No data for {sym}{mk['suffix']} ({e}).")
        if df is not None and len(df) and row is None:
            st.warning("Not enough history (needs 130+ sessions).")
        elif row is not None:
            m = st.session_state.get(MKEY)
            if m is not None and sym in set(m["symbol"]):
                mr = m[m["symbol"] == sym].iloc[0]
                row["rs_rating"], row["acc_dist"] = int(mr["rs_rating"]), mr["acc_dist"]
            else:
                row["rs_rating"], row["acc_dist"] = "load a scan", "load a scan"
            a, b, c_, d_, e_ = st.columns(5)
            a.metric("Close", f"{cur}{row['close']:,.2f}", f"{row['chg_1d']}%")
            b.metric("RS rating", row["rs_rating"])
            c_.metric("Acc/Dist grade", row["acc_dist"])
            d_.metric("Off 52-wk high", f"{row['off_high']}%")
            e_.metric("Traded value (50D avg)", f"{cur}{row['turnover']} {unit}")
            flags = [f"Trend: {'✅ up' if row['uptrend'] else '❌ not in uptrend'}",
                     f"RS line at high: {'✅' if row['rs_line_high'] else '—'}",
                     f"Liquidity ≥{cur}{mk['min_to']:g} {unit}: {'✅' if row['turnover'] >= mk['min_to'] else '❌ flag'}",
                     f"Today's CLV: {row['clv']} {'✅' if row['clv'] >= 0.4 else '(<0.4)'}",
                     f"RVOL: {row['rvol']}x", f"Dry-up days (15): {row['dry_days']}",
                     f"Patterns: {row['patterns'] or 'none detected'}"]
            st.write("  |  ".join(flags))
            rs_line = (df["Close"] / bench_close.reindex(df.index).ffill()).dropna().tail(250)
            st.plotly_chart(candle_chart(df.tail(250), sym, rs_line=rs_line), width="stretch")

            st.subheader("Position size")
            pivot = row["pivot"] if not np.isnan(row["pivot"]) else df["High"].iloc[-31:-1].max()
            entry = max(row["close"], pivot * 1.001) if row["close"] > pivot else pivot * 1.001
            p = E.size_plan(entry, row["low10"] * 0.995, capital, use_risk, max_stop)
            ext = (row["close"] / pivot - 1) * 100
            st.write(f"Pivot {cur}{pivot:,.2f} ({'above' if ext > 0 else 'below'} by {abs(ext):.1f}%).  "
                     f"Risk used: **{use_risk}%** of {cur}{capital:,} (regime cap {risk_cap}%).")
            if ext > 5:
                st.warning("Price is more than 5% above the pivot: extended, do not chase.")
            st.table(pd.DataFrame([p]).rename(columns={"stop_pct": "stop %", "risk_rs": f"risk {cur}",
                                                        "t2": "target 1:2", "t3": "target 1:3"}))
