"""Calculation engine for NSE Market Lab. Public, textbook methods only
(distribution days, follow-through days, weighted-return RS, rule-based bases).
No Streamlit imports so it can be tested on its own."""
import math
import numpy as np
import pandas as pd


def flatten(df):
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    if getattr(df.index, "tz", None) is not None:
        df.index = df.index.tz_localize(None)
    return df


# ------------------------- MARKET DIRECTION -------------------------
def distribution_days(df, window=25):
    """Down >=0.2% on higher volume than the prior day; expires after `window`
    sessions or once price closes 5%+ above that day's close."""
    c, v = df["Close"], df["Volume"]
    flag = (c.pct_change() <= -0.002) & (v > v.shift(1))
    out = []
    for d in df.index[-window:]:
        if not flag.loc[d]:
            continue
        later = c.loc[d:].iloc[1:]
        if (later >= c.loc[d] * 1.05).any():
            continue
        out.append(d)
    return out


def follow_through(df):
    """Simplified follow-through-day detector on the last 60 sessions."""
    c, v = df["Close"], df["Volume"]
    w = c.tail(60)
    if len(w) < 30:
        return "Not enough data"
    pos = int(np.argmin(w.values))
    prior_high = w.iloc[:pos + 1].max()
    if w.iloc[pos] / prior_high - 1 > -0.07:
        return "No correction low (7%+ drawdown) in the last 60 sessions"
    after = w.iloc[pos + 1:]
    if len(after) == 0:
        return "Correction low is today - no rally attempt yet"
    up = after.index[after.values > w.shift(1).loc[after.index].values]
    if len(up) == 0:
        return "Correction low set, waiting for first up-close (rally attempt not started)"
    day1 = list(after.index).index(up[0])
    n_days = len(after) - day1
    for k in range(day1 + 3, len(after)):          # day 4 onwards
        d = after.index[k]
        gain = c.loc[d] / c.shift(1).loc[d] - 1
        if gain >= 0.0125 and v.loc[d] > v.shift(1).loc[d]:
            return f"Follow-through day on {d.date()} (+{gain*100:.2f}%, day {k - day1 + 1} of rally)"
    return f"Rally attempt day {n_days} - no follow-through day yet"


def regime(idx, vol=None, base_risk=1.0):
    c = idx["Close"]
    sma50, sma200 = c.rolling(50).mean().iloc[-1], c.rolling(200).mean().iloc[-1]
    dd = distribution_days(vol) if vol is not None else None
    n = len(dd) if dd is not None else 0
    a50, a200 = bool(c.iloc[-1] > sma50), bool(c.iloc[-1] > sma200)
    if a50 and a200 and n < 4:
        risk, label = base_risk, "CONFIRMED UPTREND"
    elif not a200:
        risk, label = 0.0, "DOWNTREND (below 200 SMA)"
    else:
        risk, label = min(0.5, base_risk), "UNDER PRESSURE"
    return dict(date=c.index[-1].date(), close=float(c.iloc[-1]), sma50=float(sma50),
                sma200=float(sma200), above50=a50, above200=a200,
                dist_dates=dd, dist_count=(n if dd is not None else None),
                label=label, risk_pct=risk)


# ----------------------------- PATTERNS -----------------------------
def detect_patterns(df):
    """Rule-based approximations of common bases. Returns list of dicts."""
    n = len(df)
    if n < 130:
        return []
    c, h, l, v = (df[k].values for k in ("Close", "High", "Low", "Volume"))
    last = c[-1]
    sma50 = df["Close"].rolling(50).mean().iloc[-1]
    avg50v = df["Volume"].tail(50).mean()
    hi52 = h[-250:].max()
    out = []

    # Cup with handle
    look = min(150, n)
    hh, ll = h[-look:], l[-look:]
    p = int(np.argmax(hh[:-25]))
    peak = hh[p]
    t = p + int(np.argmin(ll[p:]))
    trough = ll[t]
    depth = (peak - trough) / peak * 100
    if 12 <= depth <= 35 and look - p >= 35 and t - p >= 15 and look - t >= 10:
        handle_high, handle_low = hh[-15:].max(), ll[-10:].min()
        handle_depth = (handle_high - handle_low) / handle_high * 100
        if (peak * 0.85 <= last <= peak * 1.03 and handle_low >= trough + 0.5 * (peak - trough)
                and handle_depth <= 15):
            out.append(dict(name="Cup with handle", pivot=float(hh[-15:-1].max()), depth=depth))

    # Double bottom
    look = min(130, n)
    hh, ll = h[-look:], l[-look:]
    sw = [i for i in range(5, look - 5) if ll[i] == ll[i - 5:i + 6].min()]
    found = None
    for a in range(len(sw)):
        for b in range(a + 1, len(sw)):
            i, j = sw[a], sw[b]
            if j - i < 15 or not (ll[i] * 0.97 <= ll[j] <= ll[i] * 1.04):
                continue
            mid = hh[i:j].max()
            if mid >= max(ll[i], ll[j]) * 1.10 and (mid - min(ll[i], ll[j])) / mid <= 0.35:
                found = (mid, (mid - min(ll[i], ll[j])) / mid * 100)
    if found and found[0] * 0.95 <= last <= found[0] * 1.05 and last > sma50:
        out.append(dict(name="Double bottom", pivot=float(found[0]), depth=found[1]))

    # Flat base (5+ weeks, depth <= 15%)
    w = 25
    top, bot = h[-w:].max(), l[-w:].min()
    d_flat = (top - bot) / top * 100
    if d_flat <= 15 and last >= top * 0.95 and last > sma50:
        out.append(dict(name="Flat base", pivot=float(h[-w:-1].max()), depth=d_flat))

    # VCP-like: three successively tighter 10-session ranges, quiet volume
    segs = [(h[-30:-20], l[-30:-20]), (h[-20:-10], l[-20:-10]), (h[-10:], l[-10:])]
    r = [(a.max() - b.min()) / a.max() for a, b in segs]
    if (r[0] > r[1] > r[2] and r[2] <= 0.08 and last > sma50 and last >= hi52 * 0.90
            and v[-10:].mean() < avg50v):
        out.append(dict(name="VCP-like", pivot=float(h[-11:-1].max()), depth=r[0] * 100))
    return out


# ---------------------------- PER STOCK -----------------------------
def analyze(sym, df, nifty_close, turnover_div=1e7):
    """turnover_div: 1e7 gives INR crore, 1e6 gives USD millions."""
    if len(df) < 130:
        return None
    c, h, l, v = df["Close"], df["High"], df["Low"], df["Volume"]
    today, prior = df.iloc[-1], df.iloc[:-1]

    def ret(k):
        return c.iloc[-1] / c.iloc[-1 - k] - 1 if len(c) > k else np.nan
    r3, r6, r9, r12 = ret(63), ret(126), ret(189), ret(252)
    parts = [(w, r) for w, r in [(0.4, r3), (0.2, r6), (0.2, r9), (0.2, r12)] if not np.isnan(r)]
    rs_score = sum(w * r for w, r in parts) / sum(w for w, _ in parts)

    rs_line = (c / nifty_close.reindex(c.index).ffill()).dropna()
    sma50, sma200 = c.rolling(50).mean().iloc[-1], c.rolling(200).mean().iloc[-1]
    avg50 = prior["Volume"].tail(50).mean()
    win = prior.tail(15)
    span = today["High"] - today["Low"]
    clv = ((today["Close"] - today["Low"]) - (today["High"] - today["Close"])) / span if span > 0 else 0.0
    chg = c.diff().tail(65)
    vv = v.tail(65)
    up_v, dn_v = vv[chg > 0].sum(), vv[chg < 0].sum()
    c252 = c.tail(252)
    pats = detect_patterns(df)
    prim = pats[0] if pats else None

    return dict(
        symbol=sym, close=round(float(c.iloc[-1]), 2),
        chg_1d=round(float(c.iloc[-1] / c.iloc[-2] - 1) * 100, 2),
        ret_3m=round(r3 * 100, 1), ret_6m=round(r6 * 100, 1),
        ret_12m=round(r12 * 100, 1) if not np.isnan(r12) else np.nan,
        rs_score=rs_score,
        rs_line_high=bool(rs_line.iloc[-1] >= rs_line.tail(250).max() * 0.999),
        above50=bool(c.iloc[-1] > sma50),
        above200=bool(np.isnan(sma200) or c.iloc[-1] > sma200),
        uptrend=bool(c.iloc[-1] > sma50 and (np.isnan(sma200) or sma50 > sma200)),
        off_high=round((1 - c.iloc[-1] / c252.max()) * 100, 1),
        new_high=bool(c.iloc[-1] >= c252.max() * 0.995),
        new_low=bool(c.iloc[-1] <= c252.min() * 1.005),
        turnover=round((prior["Close"] * prior["Volume"]).tail(50).mean() / turnover_div, 1),
        rvol=round(float(today["Volume"] / avg50), 2) if avg50 else np.nan,
        clv=round(float(clv), 2),
        dry_days=int((win["Volume"] < 0.6 * avg50).sum()),
        ad_ratio=round(float(up_v / dn_v), 2) if dn_v else 9.99,
        low10=float(win["Low"].tail(10).min()),
        pattern=prim["name"] if prim else "",
        patterns=", ".join(p["name"] for p in pats),
        pivot=round(prim["pivot"], 2) if prim else np.nan,
        pivot_dist=round((c.iloc[-1] / prim["pivot"] - 1) * 100, 1) if prim else np.nan,
        base_depth=round(prim["depth"], 1) if prim else np.nan,
    )


def add_ranks(m):
    m = m.copy()
    m["rs_rating"] = (m["rs_score"].rank(pct=True) * 98 + 1).round(0).astype(int)
    p = m["ad_ratio"].rank(pct=True)
    m["acc_dist"] = pd.cut(p, [0, .2, .4, .6, .8, 1.0], labels=list("EDCBA"), include_lowest=True).astype(str)
    return m


# ---------------------------- POSITION SIZE --------------------------
def size_plan(entry, stop_basis, capital, risk_pct, max_stop_pct=7.5):
    stop = max(stop_basis, entry * (1 - max_stop_pct / 100))
    rps = entry - stop
    if rps <= 0 or risk_pct <= 0:
        return dict(entry=entry, stop=stop, stop_pct=0.0, qty=0, risk_rs=0,
                    t2=entry, t3=entry)
    qty = min(math.floor(capital * risk_pct / 100 / rps), math.floor(capital / entry))
    return dict(entry=round(entry, 2), stop=round(stop, 2), stop_pct=round(rps / entry * 100, 1),
                qty=qty, risk_rs=round(qty * rps), t2=round(entry + 2 * rps, 2),
                t3=round(entry + 3 * rps, 2))
