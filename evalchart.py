"""Interactive stock evaluation chart and simple strength ratings (our own approximations).
No Streamlit imports."""
import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

SCHEMES = {"Blue / magenta (MarketSmith style)": ("#1d4ed8", "#d6249f"), "Green / red": ("#16a34a", "#dc2626")}
GRADES = [(1.8, "A+"), (1.55, "A"), (1.4, "A-"), (1.3, "B+"), (1.2, "B"), (1.1, "B-"), (1.0, "C+"), (0.9, "C"),
          (0.8, "C-"), (0.7, "D+"), (0.6, "D"), (0.5, "D-")]
GRADE_SCORE = {"A+": 98, "A": 92, "A-": 88, "B+": 84, "B": 78, "B-": 72, "C+": 66, "C": 60, "C-": 54,
               "D+": 46, "D": 40, "D-": 34, "E": 20}
CHART_CONFIG = {"scrollZoom": True, "displaylogo": False,
                "modeBarButtonsToRemove": ["lasso2d", "select2d"],
                "toImageButtonOptions": {"format": "png", "filename": "stock_chart", "scale": 2}}


def fmt_vol(v):
    if v >= 1e9:
        return f"{v / 1e9:.2f}B"
    if v >= 1e6:
        return f"{v / 1e6:.2f}M"
    if v >= 1e3:
        return f"{v / 1e3:.0f}k"
    return f"{v:.0f}"


def to_weekly(df):
    w = df.resample("W-FRI").agg({"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"})
    return w.dropna(subset=["Close"])


def _clamp(x, lo=1, hi=99):
    return int(max(lo, min(hi, round(x))))


# ------------------------------- ratings -------------------------------
def label_for(score):
    if score is None:
        return "N/A"
    return "GREAT" if score >= 90 else "GOOD" if score >= 80 else "FAIR" if score >= 60 else "WEAK"


def eps_strength(f):
    """1-99 from the latest quarterly results on Yahoo (EPS and sales growth, ROE, profit up on the quarter)."""
    pts = []
    if f.get("eps_yoy") is not None:
        pts.append(_clamp(50 + (f["eps_yoy"] - 1) * 100 * 0.8))
    if f.get("sales_yoy") is not None:
        pts.append(_clamp(50 + (f["sales_yoy"] - 1) * 100 * 1.2))
    if f.get("roe") is not None:
        pts.append(_clamp(f["roe"] * 3.5))
    if f.get("np_qoq") is not None:
        pts.append(80 if f["np_qoq"] else 40)
    return _clamp(sum(pts) / len(pts)) if pts else None


def price_strength_approx(rs_score):
    return None if rs_score is None or pd.isna(rs_score) else _clamp(50 + 120 * rs_score)


def buyer_grade(df):
    """A+ to E from up-day volume versus down-day volume over the last 13 weeks (65 sessions)."""
    c, v = df["Close"], df["Volume"]
    chg = c.diff().tail(65)
    vv = v.tail(65)
    up, dn = vv[chg > 0].sum(), vv[chg < 0].sum()
    ratio = up / dn if dn else 9.99
    for thr, g in GRADES:
        if ratio >= thr:
            return g, float(ratio)
    return "E", float(ratio)


def lab_score(price=None, eps=None, buyer=None, group_pct=None):
    """Weighted blend of whatever is available. Returns (letter, number) or (None, None)."""
    parts = [(0.35, price), (0.30, eps), (0.20, GRADE_SCORE.get(buyer) if buyer else None), (0.15, group_pct)]
    parts = [(w, s) for w, s in parts if s is not None]
    if len(parts) < 2:
        return None, None
    score = sum(w * s for w, s in parts) / sum(w for w, _ in parts)
    letter = "A" if score >= 85 else "B" if score >= 70 else "C" if score >= 55 else "D" if score >= 40 else "E"
    return letter, round(score)


# ------------------------------- labels -------------------------------
def _thin(idx, min_gap):
    keep, last = [], -10 ** 9
    for i in idx:
        if i - last >= min_gap:
            keep.append(i)
            last = i
    return keep


def swing_points(d, window=15, min_gap=12, max_labels=16):
    pts = []
    for kind, col in (("H", "High"), ("L", "Low")):
        s = d[col]
        roll = s.rolling(2 * window + 1, center=True, min_periods=window + 1)
        ref = roll.max() if kind == "H" else roll.min()
        for i in _thin(np.where(s.values == ref.values)[0], min_gap):
            pts.append((int(i), float(s.iloc[i]), kind))
    if len(pts) > max_labels:
        med = d["Close"].median()
        pts = sorted(pts, key=lambda p: -abs(p[1] - med))[:max_labels]
    return sorted(pts)


def volume_peaks(vol, avgv, window=20, min_mult=1.8, max_labels=16, min_gap=8):
    ref = vol.rolling(2 * window + 1, center=True, min_periods=window + 1).max()
    floor = min_mult * avgv.fillna(vol.median()).values
    cand = np.where((vol.values == ref.values) & (vol.values >= floor))[0]
    keep = _thin(cand, min_gap)
    if len(keep) > max_labels:
        keep = sorted(sorted(keep, key=lambda i: -vol.iloc[i])[:max_labels])
    return [(int(i), float(vol.iloc[i])) for i in keep]


# -------------------------------- chart --------------------------------
def build_chart(df, bench=None, symbol="", weekly=False, chart_type="OHLC bars", scheme=("#1d4ed8", "#d6249f"),
                log_price=False, log_volume=True, show_bench=True, bench_name="Index", show_rs=True, rs_rating=None,
                price_labels=True, vol_labels=True, show_ema21=False, pivot=None, height=820, months=None):
    d = to_weekly(df) if weekly else df.copy()
    d = d.dropna(subset=["Close"])
    n = len(d)
    up_c, dn_c = scheme
    ma_s, ma_l, avg_n = (10, 40, 10) if weekly else (50, 200, 50)
    c = d["Close"]
    up = (c >= c.shift(1)).fillna(True)
    vol = d["Volume"].astype(float).replace(0, np.nan)
    avgv = vol.rolling(avg_n, min_periods=max(3, avg_n // 3)).mean()
    if months:
        first = int(d.index.searchsorted(d.index[-1] - pd.DateOffset(months=months)))
    else:
        first = max(0, n - (130 if weekly else 260))
    first = min(first, max(0, n - 20))

    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.72, 0.28], vertical_spacing=0.025,
                        specs=[[{"secondary_y": True}], [{"secondary_y": False}]])
    # price bars / candles, coloured by close versus the previous close
    for mask, col in ((up, up_c), (~up, dn_c)):
        sub = d.where(mask)
        common = dict(x=d.index, open=sub["Open"], high=sub["High"], low=sub["Low"], close=sub["Close"],
                      name=symbol, showlegend=False)
        if chart_type.startswith("OHLC"):
            tr = go.Ohlc(**common, increasing=dict(line=dict(color=col, width=1.6)),
                         decreasing=dict(line=dict(color=col, width=1.6)))
        else:
            tr = go.Candlestick(**common, increasing=dict(line=dict(color=col), fillcolor=col),
                                decreasing=dict(line=dict(color=col), fillcolor=col))
        fig.add_trace(tr, row=1, col=1, secondary_y=False)
    fig.add_trace(go.Scatter(x=d.index, y=c.rolling(ma_s).mean(), name=f"{ma_s}-{'week' if weekly else 'day'} avg",
                             line=dict(color="#ef4444", width=1.4)), row=1, col=1, secondary_y=False)
    fig.add_trace(go.Scatter(x=d.index, y=c.rolling(ma_l).mean(), name=f"{ma_l}-{'week' if weekly else 'day'} avg",
                             line=dict(color="#d4a017", width=1.4)), row=1, col=1, secondary_y=False)
    if show_ema21 and not weekly:
        fig.add_trace(go.Scatter(x=d.index, y=c.ewm(span=21, adjust=False).mean(), name="21-day EMA",
                                 line=dict(color="#ec4899", width=1, dash="dot")), row=1, col=1, secondary_y=False)
    if show_bench and bench is not None:
        b = bench.reindex(d.index).ffill()
        if b.notna().sum() > 10 and pd.notna(b.iloc[first]):
            scaled = b * (c.iloc[first] / b.iloc[first])
            fig.add_trace(go.Scatter(x=d.index, y=scaled, name=f"{bench_name} (rebased)",
                                     line=dict(color="#9ca3af", width=1.1)), row=1, col=1, secondary_y=False)
    if show_rs and bench is not None:
        b = bench.reindex(d.index).ffill()
        rs = (c / b).dropna()
        if len(rs) > 10:
            vis = rs.loc[d.index[first]:]
            lo, hi = float(vis.min()), float(vis.max())
            span = max(hi - lo, 1e-9)
            fig.add_trace(go.Scatter(x=rs.index, y=rs, name="RS line (vs index)", line=dict(color="#2563eb", width=1.4)),
                          row=1, col=1, secondary_y=True)
            fig.update_yaxes(range=[lo - 0.03 * span, lo + span / 0.33], visible=False, showgrid=False,
                             secondary_y=True, row=1, col=1)
            if rs_rating is not None:
                fig.add_annotation(x=rs.index[-1], y=float(rs.iloc[-1]), xref="x", yref="y2", text=f"RS Rating {rs_rating}",
                                   showarrow=False, xanchor="right", yshift=-12, font=dict(size=10, color="#2563eb"))
    if price_labels:
        for i, p, kind in swing_points(d):
            fig.add_annotation(x=d.index[i], y=p, xref="x", yref="y", text=f"{p:,.1f}", showarrow=False,
                               yshift=11 if kind == "H" else -11, font=dict(size=9, color="#374151"))
    if pivot is not None and pd.notna(pivot):
        fig.add_hline(y=pivot, line_dash="dot", line_color="#6b7280", annotation_text="pivot (buy point)",
                      annotation_position="top left", row=1, col=1, secondary_y=False)
    last = float(c.iloc[-1])
    fig.add_annotation(x=1, xref="paper", y=last, yref="y", text=f"{last:,.1f}", showarrow=False, xanchor="left",
                       bgcolor="#111827", font=dict(color="white", size=11), borderpad=3)

    # volume panel
    for mask, col, nm in ((up, up_c, "Volume (up day)"), (~up, dn_c, "Volume (down day)")):
        fig.add_trace(go.Bar(x=d.index[mask], y=vol[mask], marker_color=col, name=nm, showlegend=False,
                             hovertemplate="%{y:,.0f}<extra></extra>"), row=2, col=1)
    fig.add_trace(go.Scatter(x=d.index, y=avgv, name=f"Average volume ({avg_n}-{'week' if weekly else 'day'})",
                             line=dict(color="#ef4444", width=1.8)), row=2, col=1)
    if vol_labels:
        for i, v in volume_peaks(vol, avgv):
            fig.add_annotation(x=d.index[i], y=v, xref="x", yref="y3", text=fmt_vol(v), showarrow=False, yshift=9,
                               font=dict(size=9, color="#374151"))
    lastv = vol.dropna().iloc[-1] if vol.notna().any() else None
    if lastv is not None:
        fig.add_annotation(x=1, xref="paper", y=float(lastv), yref="y3", text=fmt_vol(lastv), showarrow=False,
                           xanchor="left", bgcolor="#111827", font=dict(color="white", size=10), borderpad=2)
        if pd.notna(avgv.iloc[-1]):
            fig.add_annotation(x=1, xref="paper", y=float(avgv.iloc[-1]), yref="y3", text=f"avg {fmt_vol(avgv.iloc[-1])}",
                               showarrow=False, xanchor="left", xshift=0, yshift=-14,
                               bgcolor="#ef4444", font=dict(color="white", size=9), borderpad=2)
    if log_volume and vol.notna().any():
        lo = max(float(vol.min()), float(vol.quantile(0.01))) * 0.5
        fig.update_yaxes(type="log", range=[np.log10(lo), np.log10(float(vol.max()) * 1.7)], row=2, col=1)
    if log_price:
        fig.update_yaxes(type="log", row=1, col=1, secondary_y=False)

    # axes, ranges and layout
    pad = pd.Timedelta(days=21 if weekly else 6)
    x0, x1 = d.index[first], d.index[-1] + pad
    fig.update_xaxes(range=[x0, x1], showspikes=True, spikemode="across", spikethickness=1, spikecolor="#9ca3af",
                     rangeslider_visible=False)
    if not weekly:
        holidays = pd.bdate_range(d.index[0], d.index[-1]).difference(d.index)
        fig.update_xaxes(rangebreaks=[dict(bounds=["sat", "mon"]), dict(values=[x.strftime("%Y-%m-%d") for x in holidays])])
    fig.update_xaxes(rangeselector=dict(buttons=[
        dict(count=1, label="1M", step="month", stepmode="backward"), dict(count=3, label="3M", step="month", stepmode="backward"),
        dict(count=6, label="6M", step="month", stepmode="backward"), dict(count=1, label="1Y", step="year", stepmode="backward"),
        dict(count=2, label="2Y", step="year", stepmode="backward"), dict(step="all", label="All")],
        x=0, y=1.07, bgcolor="rgba(127,127,127,.12)"), row=1, col=1)
    fig.update_yaxes(side="right", showgrid=True, gridcolor="rgba(127,127,127,.18)", secondary_y=False, row=1, col=1)
    fig.update_yaxes(side="right", showgrid=True, gridcolor="rgba(127,127,127,.18)", row=2, col=1)
    fig.update_layout(height=height, hovermode="x unified", margin=dict(l=10, r=78, t=46, b=10), template="plotly_white",
                      legend=dict(orientation="h", x=0.2, y=1.06, font=dict(size=11)), bargap=0.15,
                      dragmode="pan", uirevision=f"{symbol}-{weekly}")
    return fig
