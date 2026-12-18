"""Stock evaluation helpers: a MarketSmith-style price chart and this app's own rating cards.
No Streamlit imports. The ratings are this app's own approximations, not MarketSmith's."""
import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

PALETTES = {"Blue / magenta": ("#2563eb", "#d946ef"), "Green / red": ("#16a34a", "#dc2626")}
WORD_COLOR = {"GREAT": "#2563eb", "GOOD": "#16a34a", "FAIR": "#6b7280", "WEAK": "#dc2626", "N/A": "#9ca3af"}


def human(n):
    n = float(n)
    for lim, suf in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(n) >= lim:
            return f"{n / lim:.2f}{suf}".replace(".00", "")
    return f"{n:.0f}"


def to_weekly(df):
    agg = {"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"}
    return df.resample("W-FRI").agg(agg).dropna(subset=["Close"])


def swing_points(v, window=10, n=9):
    """Dates of recent swing highs and lows (the highest high / lowest low within +-window bars)."""
    hi, lo = v["High"], v["Low"]
    k = 2 * window + 1
    highs = v.index[(hi == hi.rolling(k, center=True).max()).values]
    lows = v.index[(lo == lo.rolling(k, center=True).min()).values]
    return highs[-n:], lows[-n:]


def build_chart(df, bench=None, palette=("#2563eb", "#d946ef"), weekly=False, months=12, log=False, candles=False,
                show_index=True, show_rs=True, index_name="Index", rs_note=""):
    d = to_weekly(df) if weekly else df.copy()
    short, long_ = (10, 40) if weekly else (50, 200)
    unit = "week" if weekly else "day"
    d["MA_S"] = d["Close"].rolling(short).mean()
    d["MA_L"] = d["Close"].rolling(long_).mean()
    d["VMA"] = d["Volume"].rolling(short).mean()
    v = d.loc[d.index >= d.index[-1] - pd.DateOffset(months=months)]
    up, dn = palette
    prev = d["Close"].shift(1).loc[v.index].fillna(v["Open"])
    rising = (v["Close"] >= prev).values
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.74, 0.26], vertical_spacing=0.02)
    if candles:
        fig.add_trace(go.Candlestick(x=v.index, open=v["Open"], high=v["High"], low=v["Low"], close=v["Close"], name="Price",
                                     increasing_line_color=up, increasing_fillcolor=up,
                                     decreasing_line_color=dn, decreasing_fillcolor=dn), row=1, col=1)
    else:
        fig.add_trace(go.Ohlc(x=v.index, open=v["Open"], high=v["High"], low=v["Low"], close=v["Close"], name="Price",
                              increasing_line_color=up, decreasing_line_color=dn, line=dict(width=1.7)), row=1, col=1)
    fig.add_trace(go.Scatter(x=v.index, y=v["MA_S"], name=f"{short}-{unit} average", line=dict(color="#f97316", width=1.4)), row=1, col=1)
    fig.add_trace(go.Scatter(x=v.index, y=v["MA_L"], name=f"{long_}-{unit} average", line=dict(color="#d4a017", width=1.4)), row=1, col=1)
    if bench is not None and len(bench):
        b = bench.reindex(d.index).ffill().loc[v.index]
        if show_index and b.notna().all():
            fig.add_trace(go.Scatter(x=v.index, y=b / b.iloc[0] * v["Close"].iloc[0], name=index_name,
                                     line=dict(color="#6b7280", width=1)), row=1, col=1)
        rs = (d["Close"] / bench.reindex(d.index).ffill()).loc[v.index]
        if show_rs and rs.notna().all() and rs.max() > rs.min():
            lo_p, hi_p = v["Low"].min(), v["High"].max()
            scaled = lo_p + (rs - rs.min()) / (rs.max() - rs.min()) * (hi_p - lo_p) * 0.2
            fig.add_trace(go.Scatter(x=v.index, y=scaled, name=f"RS line vs {index_name}{rs_note}",
                                     line=dict(color="#6366f1", width=1.3)), row=1, col=1)
    hi_i, lo_i = swing_points(v, 8 if weekly else 10)
    fig.add_trace(go.Scatter(x=hi_i, y=v.loc[hi_i, "High"], mode="text", text=[f"{x:,.1f}" for x in v.loc[hi_i, "High"]],
                             textposition="top center", textfont=dict(size=10), showlegend=False, hoverinfo="skip"), row=1, col=1)
    fig.add_trace(go.Scatter(x=lo_i, y=v.loc[lo_i, "Low"], mode="text", text=[f"{x:,.1f}" for x in v.loc[lo_i, "Low"]],
                             textposition="bottom center", textfont=dict(size=10), showlegend=False, hoverinfo="skip"), row=1, col=1)
    last = float(v["Close"].iloc[-1])
    fig.add_annotation(x=v.index[-1], y=last, text=f"{last:,.1f}", showarrow=False, xanchor="left", xshift=6,
                       bgcolor="#111827", font=dict(color="white", size=11), row=1, col=1)
    fig.add_trace(go.Bar(x=v.index, y=v["Volume"], marker_color=[up if r else dn for r in rising], name="Volume"), row=2, col=1)
    fig.add_trace(go.Scatter(x=v.index, y=v["VMA"], name=f"{short}-{unit} average volume", line=dict(color="#ef4444", width=1.3)),
                  row=2, col=1)
    top = v["Volume"].nlargest(7)
    fig.add_trace(go.Scatter(x=top.index, y=top.values, mode="text", text=[human(x) for x in top.values],
                             textposition="top center", textfont=dict(size=9), showlegend=False, hoverinfo="skip"), row=2, col=1)
    fig.update_layout(height=760, margin=dict(l=10, r=70, t=30, b=10), xaxis_rangeslider_visible=False,
                      xaxis2_rangeslider_visible=False, hovermode="x unified", legend=dict(orientation="h", y=1.05))
    fig.update_yaxes(side="right", showgrid=True, gridcolor="rgba(127,127,127,.15)")
    if log:
        fig.update_yaxes(type="log", row=1, col=1)
    if not weekly:
        fig.update_xaxes(rangebreaks=[dict(bounds=["sat", "mon"])])
    return fig


# ------------------------------- ratings -------------------------------
_EPS_PTS = [(-100, 1), (-25, 20), (0, 42), (10, 55), (25, 70), (40, 80), (70, 90), (100, 95), (200, 99)]
_GRADES = [(1.8, "A+"), (1.5, "A"), (1.3, "A-"), (1.15, "B+"), (1.0, "B"), (0.9, "B-"), (0.8, "C+"), (0.7, "C"),
           (0.6, "C-"), (0.5, "D+"), (0.4, "D"), (0.0, "E")]
GRADE_SCORE = {"A+": 98, "A": 92, "A-": 87, "B+": 82, "B": 77, "B-": 72, "C+": 65, "C": 58, "C-": 50, "D+": 42, "D": 35, "E": 15}


def eps_rating(growth_pct, profit_up=None):
    """1-99 from the latest quarter's year-on-year EPS growth on a fixed scale (not a percentile)."""
    if growth_pct is None or (isinstance(growth_pct, float) and np.isnan(growth_pct)):
        return None
    xs, ys = zip(*_EPS_PTS)
    r = float(np.interp(growth_pct, xs, ys)) + (3 if profit_up else 0)
    return int(min(99, max(1, round(r))))


def demand_grade(ad_ratio):
    """A+ to E from the 13-week ratio of volume on up days to volume on down days."""
    if ad_ratio is None or (isinstance(ad_ratio, float) and np.isnan(ad_ratio)):
        return None
    return next(g for lim, g in _GRADES if ad_ratio >= lim)


def rs_rating_from_scan(metrics, rs_score):
    return int(round(float((metrics["rs_score"] < rs_score).mean()) * 98 + 1))


def group_rank(metrics, industry):
    g = (metrics.groupby("industry")["rs_rating"].agg(["median", "count"]).query("count >= 3")
         .sort_values("median", ascending=False))
    if industry not in g.index:
        return None
    return list(g.index).index(industry) + 1, len(g)


def word_numeric(r):
    return "N/A" if r is None else "GREAT" if r >= 90 else "GOOD" if r >= 80 else "FAIR" if r >= 60 else "WEAK"


def word_grade(g):
    return "N/A" if g is None else {"A": "GREAT", "B": "GOOD", "C": "FAIR"}.get(g[0], "WEAK")


def word_group(rank_total):
    if rank_total is None:
        return "N/A"
    p = rank_total[0] / rank_total[1]
    return "GREAT" if p <= 0.2 else "GOOD" if p <= 0.4 else "FAIR" if p <= 0.7 else "WEAK"


def overall_score(parts):
    vals = [p for p in parts if p is not None]
    if len(vals) < 2:
        return None, None
    s = float(np.mean(vals))
    return ("A" if s >= 88 else "B" if s >= 75 else "C" if s >= 60 else "D" if s >= 45 else "E"), round(s)


def rating_cards_html(cards):
    out = []
    for c in cards:
        col = WORD_COLOR.get(c["word"], "#6b7280")
        pct = 0 if c["pct"] is None else max(3, min(100, c["pct"]))
        out.append(f'<div class="rate-card"><div class="rate-label">{c["label"]}</div>'
                   f'<div class="rate-val" style="color:{col}">{c["word"]} : {c["text"]}</div>'
                   f'<div class="rate-bar"><div style="width:{pct}%;background:{col}"></div></div></div>')
    return '<div class="rate-row">' + "".join(out) + "</div>"


def header_html(name, price, chg, chg_pct, vol, vol_chg_pct, cur):
    col = "#2563eb" if chg >= 0 else "#d946ef"
    vcol = "#2563eb" if vol_chg_pct >= 0 else "#d946ef"
    return (f'<div class="sx-head"><span class="sx-title">{name} Share Price: <b>{cur}{price:,.2f}</b></span>'
            f'<span style="color:{col};font-weight:600">{chg:+,.2f} {chg_pct:+.2f}%</span>'
            f'<span class="sx-vol">Vol: {vol:,.0f} <span style="color:{vcol};font-weight:600">{vol_chg_pct:+.2f}%</span></span></div>')
