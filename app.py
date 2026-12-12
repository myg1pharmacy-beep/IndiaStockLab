import io
import numpy as np
import pandas as pd
import requests
import streamlit as st
import yfinance as yf
import plotly.graph_objects as go
from plotly.subplots import make_subplots

import engine as E

st.set_page_config(page_title="NSE Market Lab", page_icon="📈", layout="wide")

INDICES = {"Nifty 50": "^NSEI", "Nifty Bank": "^NSEBANK", "Nifty 500": "^CRSLDX"}
VOL_PROXY = {"^NSEI": "NIFTYBEES.NS", "^NSEBANK": "BANKBEES.NS"}   # Yahoo has no index volume
NIFTY500_URL = "https://niftyindices.com/IndexConstituent/ind_nifty500list.csv"


# ------------------------------ DATA --------------------------------
@st.cache_data(ttl=3600, show_spinner=False)
def get_history(ticker, period="2y"):
    df = E.flatten(yf.download(ticker, period=period, auto_adjust=True, progress=False))
    return df.dropna(subset=["Close"])


@st.cache_data(ttl=12 * 3600, show_spinner=False)
def fetch_universe():
    r = requests.get(NIFTY500_URL, headers={"User-Agent": "Mozilla/5.0"}, timeout=20)
    r.raise_for_status()
    df = pd.read_csv(io.StringIO(r.text)).rename(columns={"Company Name": "Company"})
    return df[["Symbol", "Company", "Industry"]]


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def build_dataset(symbols: tuple, industries: tuple):
    nifty = get_history("^NSEI")["Close"]
    ind = dict(zip(symbols, industries))
    tickers = [s + ".NS" for s in symbols]
    rows = []
    for i in range(0, len(tickers), 100):
        chunk = tickers[i:i + 100]
        raw = yf.download(chunk, period="2y", auto_adjust=True, group_by="ticker",
                          threads=True, progress=False)
        for t in chunk:
            try:
                d = raw[t] if len(chunk) > 1 else raw
                d = E.flatten(d.copy()).dropna(subset=["Close"])
                r = E.analyze(t[:-3], d, nifty)
                if r:
                    r["industry"] = ind.get(t[:-3], "-")
                    rows.append(r)
            except Exception:
                continue
    return E.add_ranks(pd.DataFrame(rows)) if rows else pd.DataFrame()


def get_metrics():
    """Load (once per session) the scanned-universe metrics table."""
    if "metrics" in st.session_state:
        return st.session_state["metrics"]
    up = st.session_state.get("uploaded_universe")
    try:
        uni = up if up is not None else fetch_universe()
    except Exception as e:
        st.error(f"Could not fetch the Nifty 500 list ({e}). Upload a CSV with a 'Symbol' column in the sidebar.")
        return None
    uni = uni.head(scan_size)
    if "Industry" not in uni:
        uni["Industry"] = "-"
    with st.spinner(f"Downloading and scoring {len(uni)} stocks (first run takes a few minutes)..."):
        m = build_dataset(tuple(uni["Symbol"].astype(str).str.strip()), tuple(uni["Industry"].fillna("-")))
    if m.empty:
        st.error("No data came back from Yahoo Finance. Try again in a few minutes.")
        return None
    st.session_state["metrics"] = m
    return m


# ----------------------------- SIDEBAR ------------------------------
st.sidebar.title("📈 NSE Market Lab")
page = st.sidebar.radio("Page", ["Market Direction", "RS Leaders", "Base Patterns",
                                 "Industry Groups", "Stock Checkup"])
st.sidebar.markdown("---")
capital = st.sidebar.number_input("Trading capital (₹)", 10_000, 100_000_000, 1_000_000, step=50_000)
base_risk = st.sidebar.slider("Risk per trade (%)", 0.25, 2.0, 1.0, 0.25)
max_stop = st.sidebar.slider("Max stop-loss (%)", 3.0, 12.0, 7.5, 0.5)
scan_size = st.sidebar.slider("Stocks to scan (Nifty 500 order)", 100, 500, 500, 50,
                              help="Lower = faster first load")
up = st.sidebar.file_uploader("Or upload your own universe (CSV: Symbol[, Industry])", type="csv")
if up is not None:
    st.session_state["uploaded_universe"] = pd.read_csv(up)
if st.sidebar.button("Refresh all data"):
    st.cache_data.clear()
    st.session_state.pop("metrics", None)
    st.rerun()
st.sidebar.caption("Educational tool built on public methods. Not investment advice. "
                   "Free Yahoo data can be stale; verify on your broker chart.")


# --------------------------- MARKET REGIME --------------------------
def index_regime(ticker):
    idx = get_history(ticker)
    vol = idx if idx["Volume"].tail(60).sum() > 0 else (
        get_history(VOL_PROXY[ticker]) if ticker in VOL_PROXY else None)
    return idx, vol, E.regime(idx, vol, base_risk)


try:
    _, _, nifty_reg = index_regime("^NSEI")
except Exception as e:
    st.error(f"Could not load Nifty data from Yahoo Finance: {e}")
    st.stop()

colour = {"CONFIRMED UPTREND": "green", "UNDER PRESSURE": "orange"}.get(nifty_reg["label"], "red")
st.markdown(f"**Market regime (Nifty 50, {nifty_reg['date']}):** :{colour}[{nifty_reg['label']}] "
            f"→ risk cap **{nifty_reg['risk_pct']}%** per trade")
risk_cap = nifty_reg["risk_pct"]


# ------------------------------ PAGES -------------------------------
def candle_chart(df, title, rs_line=None, dist_dates=None):
    rows = 3 if rs_line is not None else 2
    heights = [0.6, 0.2, 0.2][:rows] if rows == 3 else [0.75, 0.25]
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
        fig.add_trace(go.Scatter(x=rs_line.index, y=rs_line, name="RS line vs Nifty",
                                 line=dict(color="#8b5cf6")), row=3, col=1)
    fig.update_layout(title=title, height=720, xaxis_rangeslider_visible=False,
                      margin=dict(l=10, r=10, t=50, b=10), legend=dict(orientation="h"))
    return fig


if page == "Market Direction":
    st.header("Market Direction")
    name = st.selectbox("Index", list(INDICES))
    ticker = INDICES[name]
    idx, vol, reg = index_regime(ticker)
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Close", f"{reg['close']:,.0f}")
    c2.metric("vs 50 SMA", "Above" if reg["above50"] else "Below", f"{reg['sma50']:,.0f}", delta_color="off")
    c3.metric("vs 200 SMA", "Above" if reg["above200"] else "Below", f"{reg['sma200']:,.0f}", delta_color="off")
    c4.metric("Distribution days (25)", reg["dist_count"] if reg["dist_count"] is not None else "n/a")
    st.info(f"**Status:** {reg['label']}  |  **Follow-through:** {E.follow_through(idx)}")
    if vol is None:
        st.warning("No volume data for this index on Yahoo, so distribution days can't be counted.")
    elif vol is not idx:
        st.caption(f"Index volume unavailable on Yahoo; distribution days use {VOL_PROXY[ticker]} as a proxy.")
    st.plotly_chart(candle_chart(idx.tail(250), name, dist_dates=reg["dist_dates"]), use_container_width=True)

    st.subheader("Breadth (scanned universe)")
    m = st.session_state.get("metrics")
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
    st.header("Relative Strength Leaders")
    m = get_metrics()
    if m is not None:
        f1, f2, f3, f4 = st.columns(4)
        min_rs = f1.slider("Min RS rating", 1, 99, 80)
        min_to = f2.number_input("Min traded value (₹ Cr)", 0.0, 500.0, 5.0)
        uptrend = f3.checkbox("Uptrend only (price > 50 SMA > 200 SMA)", True)
        rs_hi = f4.checkbox("RS line at 52-wk high", False)
        d = m[(m["rs_rating"] >= min_rs) & (m["turnover_cr"] >= min_to)]
        if uptrend:
            d = d[d["uptrend"]]
        if rs_hi:
            d = d[d["rs_line_high"]]
        cols = ["symbol", "industry", "close", "chg_1d", "rs_rating", "acc_dist", "ret_3m", "ret_6m",
                "ret_12m", "off_high", "rs_line_high", "turnover_cr", "pattern"]
        d = d.sort_values("rs_rating", ascending=False)[cols]
        st.caption(f"{len(d)} stocks match. RS rating = percentile rank of a weighted 3/6/9/12-month return "
                   "across the scanned universe. Acc/Dist grade = percentile of 13-week up vs down volume.")
        st.dataframe(d, use_container_width=True, hide_index=True)
        st.download_button("Download CSV", d.to_csv(index=False), "rs_leaders.csv")

elif page == "Base Patterns":
    st.header("Base Pattern Scanner")
    m = get_metrics()
    if m is not None:
        f1, f2, f3 = st.columns(3)
        kinds = f1.multiselect("Patterns", ["Cup with handle", "Double bottom", "Flat base", "VCP-like"],
                               default=["Cup with handle", "Flat base", "VCP-like", "Double bottom"])
        min_rs = f2.slider("Min RS rating", 1, 99, 70)
        min_to = f3.number_input("Min traded value (₹ Cr)", 0.0, 500.0, 5.0)
        d = m[(m["pattern"].isin(kinds)) & (m["rs_rating"] >= min_rs) & (m["turnover_cr"] >= min_to)].copy()
        if d.empty:
            st.info("No stocks match right now.")
        else:
            plans = []
            for _, r in d.iterrows():
                entry = max(r["close"], r["pivot"] * 1.001)
                p = E.size_plan(entry, r["low10"] * 0.995, capital, min(base_risk, risk_cap), max_stop)
                plans.append(p)
            pl = pd.DataFrame(plans, index=d.index).rename(columns={"entry": "entry_px"})
            d = pd.concat([d, pl], axis=1)
            d["status"] = np.where(d["pivot_dist"] > 0, "Above pivot", "Below pivot")
            cols = ["symbol", "industry", "pattern", "status", "rs_rating", "pivot", "pivot_dist", "base_depth",
                    "rvol", "dry_days", "clv", "entry_px", "stop", "stop_pct", "qty", "t2", "t3"]
            d = d.sort_values(["pivot_dist"], key=lambda s: s.abs())[cols]
            st.caption(f"Position sizes use risk {min(base_risk, risk_cap)}% of ₹{capital:,} "
                       f"(sidebar risk, capped by market regime), stop = contraction low capped at {max_stop}%. "
                       "Rule-based detection gives false positives. Eyeball every chart in Stock Checkup.")
            st.dataframe(d, use_container_width=True, hide_index=True)
            st.download_button("Download CSV", d.to_csv(index=False), "patterns.csv")

elif page == "Industry Groups":
    st.header("Industry Group Strength")
    m = get_metrics()
    if m is not None:
        g = (m.groupby("industry")
             .agg(stocks=("symbol", "count"), median_rs=("rs_rating", "median"),
                  median_3m=("ret_3m", "median"), pct_above_50=("above50", "mean"),
                  pct_near_high=("off_high", lambda s: (s <= 10).mean()))
             .query("stocks >= 3").reset_index())
        g["pct_above_50"] = (g["pct_above_50"] * 100).round(0)
        g["pct_near_high"] = (g["pct_near_high"] * 100).round(0)
        g["rank"] = g["median_rs"].rank(ascending=False, method="min").astype(int)
        g = g.sort_values("rank")
        fig = go.Figure(go.Bar(x=g["median_rs"].head(30)[::-1], y=g["industry"].head(30)[::-1], orientation="h"))
        fig.update_layout(height=700, title="Top groups by median member RS rating",
                          margin=dict(l=10, r=10, t=50, b=10))
        st.plotly_chart(fig, use_container_width=True)
        st.dataframe(g, use_container_width=True, hide_index=True)
        pick = st.selectbox("Show members of", g["industry"])
        st.dataframe(m[m["industry"] == pick].sort_values("rs_rating", ascending=False)
                     [["symbol", "close", "rs_rating", "acc_dist", "ret_3m", "off_high", "pattern"]],
                     use_container_width=True, hide_index=True)

else:
    st.header("Stock Checkup")
    sym = st.text_input("NSE symbol", "RELIANCE").strip().upper().replace(".NS", "")
    if sym:
        try:
            df = get_history(sym + ".NS")
            nifty = get_history("^NSEI")["Close"]
            row = E.analyze(sym, df, nifty)
        except Exception as e:
            df, row = None, None
            st.error(f"No data for {sym}.NS ({e}). It may be an SME or renamed ticker.")
        if df is not None and row is None:
            st.warning("Not enough history (needs 130+ sessions).")
        elif row is not None:
            m = st.session_state.get("metrics")
            if m is not None and sym in set(m["symbol"]):
                mr = m[m["symbol"] == sym].iloc[0]
                row["rs_rating"], row["acc_dist"] = int(mr["rs_rating"]), mr["acc_dist"]
            else:
                row["rs_rating"], row["acc_dist"] = "load a scan", "load a scan"
            a, b, c_, d_, e_ = st.columns(5)
            a.metric("Close", f"₹{row['close']:,.2f}", f"{row['chg_1d']}%")
            b.metric("RS rating", row["rs_rating"])
            c_.metric("Acc/Dist grade", row["acc_dist"])
            d_.metric("Off 52-wk high", f"{row['off_high']}%")
            e_.metric("Traded value (50D avg)", f"₹{row['turnover_cr']} Cr")
            flags = [f"Trend: {'✅ up' if row['uptrend'] else '❌ not in uptrend'}",
                     f"RS line at high: {'✅' if row['rs_line_high'] else '—'}",
                     f"Liquidity ≥₹5 Cr: {'✅' if row['turnover_cr'] >= 5 else '❌ flag'}",
                     f"Today's CLV: {row['clv']} {'✅' if row['clv'] >= 0.4 else '(<0.4)'}",
                     f"RVOL: {row['rvol']}x", f"Dry-up days (15): {row['dry_days']}",
                     f"Patterns: {row['patterns'] or 'none detected'}"]
            st.write("  |  ".join(flags))
            rs_line = (df["Close"] / nifty.reindex(df.index).ffill()).dropna().tail(250)
            st.plotly_chart(candle_chart(df.tail(250), f"{sym}", rs_line=rs_line), use_container_width=True)

            st.subheader("Position size")
            pivot = row["pivot"] if not np.isnan(row["pivot"]) else df["High"].iloc[-31:-1].max()
            entry = max(row["close"], pivot * 1.001) if row["close"] > pivot else pivot * 1.001
            p = E.size_plan(entry, row["low10"] * 0.995, capital, min(base_risk, risk_cap), max_stop)
            ext = (row["close"] / pivot - 1) * 100
            st.write(f"Pivot ₹{pivot:,.2f} ({'above' if ext > 0 else 'below'} by {abs(ext):.1f}%).  "
                     f"Risk used: **{min(base_risk, risk_cap)}%** of ₹{capital:,} (regime cap {risk_cap}%).")
            if ext > 5:
                st.warning("Price is more than 5% above the pivot: extended, do not chase.")
            st.table(pd.DataFrame([p]).rename(columns={"stop_pct": "stop %", "risk_rs": "risk ₹",
                                                        "t2": "target 1:2", "t3": "target 1:3"}))
