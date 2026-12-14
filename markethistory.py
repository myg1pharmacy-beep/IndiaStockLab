"""Four-state market condition history (confirmed uptrend, uptrend under pressure, rally attempt,
correction). No Streamlit imports.

The thresholds were calibrated against the MarketSmith India Nifty history for 31-Mar-2026 to
16-Oct-2026 (11 transitions, all reproduced). They are reverse-engineered, not official, and one
rule (how an 'under pressure' market returns to 'confirmed') had no example in that period."""
import io
import re

import numpy as np
import pandas as pd

CONF, PRESS, CORR, RA = "Confirmed Uptrend", "Uptrend Under Pressure", "Market in Correction", "Rally Attempt"
ICON = {CONF: "🟢 📈", PRESS: "🟤 📈", RA: "⚪ ↔", CORR: "🔴 📉"}
COLOR = {CONF: "#16a34a", PRESS: "#92400e", RA: "#9ca3af", CORR: "#dc2626"}
DEFAULTS = dict(pressure_n=6, correction_n=7, ftd_gain=1.25, ra_sessions=2, ftd_min=3, recover_dd=2)

DEFAULT_REFERENCE = """31-Mar-2026,07-Apr-2026,Correction
08-Apr-2026,08-Apr-2026,Rally Attempt
09-Apr-2026,12-May-2026,Confirmed Uptrend
13-May-2026,08-Sep-2026,Under Pressure
09-Sep-2026,18-Sep-2026,Correction
19-Sep-2026,24-Sep-2026,Rally Attempt
25-Sep-2026,06-Oct-2026,Correction
07-Oct-2026,08-Oct-2026,Rally Attempt
09-Oct-2026,13-Oct-2026,Correction
14-Oct-2026,15-Oct-2026,Rally Attempt
16-Oct-2026,Current-Date,Confirmed Uptrend"""


# ------------------------------ data ------------------------------
def _num(s):
    return pd.to_numeric(s.astype(str).str.replace(",", "").str.replace("%", "").str.strip(), errors="coerce")


def _vol(s):
    mult = {"K": 1e3, "M": 1e6, "B": 1e9}

    def one(x):
        x = str(x).strip().replace(",", "")
        if not x or x in ("-", "nan"):
            return 0.0
        m = re.match(r"^([0-9.]+)\s*([KMB]?)$", x, re.I)
        return float(m.group(1)) * mult.get(m.group(2).upper(), 1) if m else np.nan
    return s.map(one)


def read_investing(file_obj):
    """Reads an Investing.com style history (Date, Price, Open, High, Low, Vol., Change %), CSV or tab separated."""
    raw = file_obj.read()
    text = raw.decode("utf-8-sig", errors="ignore") if isinstance(raw, bytes) else raw
    df = pd.read_csv(io.StringIO(text), sep=None, engine="python")
    low = {str(c).strip().lower(): c for c in df.columns}

    def col(*names):
        return next((low[n] for n in names if n in low), None)
    dcol, pcol = col("date"), col("price", "close")
    if dcol is None or pcol is None:
        raise ValueError("Need 'Date' and 'Price' (or 'Close') columns")
    out = pd.DataFrame({"Close": _num(df[pcol]).values}, index=pd.to_datetime(df[dcol], dayfirst=True, errors="coerce"))
    for name, keys in (("Open", ("open",)), ("High", ("high",)), ("Low", ("low",))):
        c = col(*keys)
        out[name] = _num(df[c]).values if c is not None else out["Close"].values
    vc = col("vol.", "volume", "vol")
    out["Volume"] = _vol(df[vc]).values if vc is not None else 0.0
    out = out[out.index.notna()].dropna(subset=["Close"]).sort_index()
    return out[~out.index.duplicated()][["Open", "High", "Low", "Close", "Volume"]]


# ----------------------------- the machine ------------------------------
def market_condition_history(df, vol=None, **params):
    """df needs Close and Low. vol: optional Series of index volume (else df['Volume']).
    Returns (states Series indexed by trading day, periods DataFrame, info dict)."""
    p = {**DEFAULTS, **params}
    c, lo = df["Close"].values.astype(float), df["Low"].values.astype(float)
    v = (vol.reindex(df.index).fillna(0) if vol is not None else df["Volume"]).values.astype(float)
    n = len(c)
    if n < 60 or v.sum() == 0:
        raise ValueError("Need at least 60 sessions with index volume")
    chg = np.r_[np.nan, c[1:] / c[:-1] - 1] * 100
    dist = np.r_[False, (chg[1:] <= -0.2) & (v[1:] > v[:-1])]

    def count(i, start):
        return sum(1 for j in range(max(start, i - 24), i + 1)
                   if dist[j] and not (c[j + 1:i + 1] >= c[j] * 1.05).any())

    state, ustart, low_price, low_day = CONF, 0, lo[0], 0
    states = [state]
    for i in range(1, n):
        up = c[i] > c[i - 1]
        if state in (CONF, PRESS):
            k = count(i, ustart)
            if k >= p["correction_n"]:
                state, low_price, low_day = CORR, lo[i], i
            elif k >= p["pressure_n"] and state == CONF:
                state = PRESS
            elif state == PRESS and k <= p["recover_dd"] and c[i] >= c[max(0, i - 250):i + 1].max():
                state = CONF
        elif state == CORR:
            if lo[i] < low_price:
                low_price, low_day = lo[i], i
            elif up and i - low_day >= p["ra_sessions"]:
                state = RA
        else:                                                    # rally attempt
            if lo[i] < low_price:
                state, low_price, low_day = CORR, lo[i], i
            elif chg[i] >= p["ftd_gain"] and v[i] > v[i - 1] and i - low_day >= p["ftd_min"]:
                state, ustart = CONF, i
        states.append(state)
    st = pd.Series(states, index=df.index)
    info = dict(state=state, dist_count=count(n - 1, ustart) if state in (CONF, PRESS) else None,
                uptrend_start=df.index[ustart] if state in (CONF, PRESS) else None, last_date=df.index[-1],
                last_close=float(c[-1]), last_chg=float(chg[-1]), vol_up=bool(v[-1] > v[-2]),
                low_date=df.index[low_day] if state in (CORR, RA) else None,
                low_price=float(low_price) if state in (CORR, RA) else None,
                sessions_since_low=(n - 1 - low_day) if state in (CORR, RA) else None,
                ra_sessions=p["ra_sessions"], ftd_min=p["ftd_min"], ftd_gain=p["ftd_gain"],
                pressure_n=p["pressure_n"], correction_n=p["correction_n"])
    return st, periods_table(st), info


def periods_table(states):
    rows, prev = [], None
    for d, s in states.items():
        if s != prev:
            rows.append(dict(state=s, start=(d + pd.Timedelta(days=1)).normalize()))
            prev = s
    for a, b in zip(rows, rows[1:]):
        a["end"] = b["start"] - pd.Timedelta(days=1)
    if rows:
        rows[-1]["end"] = None
    return pd.DataFrame(rows)


def display_table(per):
    t = per.iloc[::-1].copy()
    return pd.DataFrame({
        "Start Date": t["start"].dt.strftime("%d-%b-%Y"),
        "End Date": t["end"].apply(lambda x: "Current-Date" if pd.isna(x) else x.strftime("%d-%b-%Y")),
        "Market Trend": t["state"].map(lambda s: f"{ICON[s]}  {s}")}).reset_index(drop=True)


# ------------------------- compare with a reference -------------------------
def _norm_state(txt):
    t = txt.strip().lower()
    if "press" in t:
        return PRESS
    if "rally" in t:
        return RA
    if "correct" in t or "down" in t:
        return CORR
    if "confirm" in t or "up" in t:
        return CONF
    return None


def compare(ref_text, per):
    rows = []
    for line in ref_text.strip().splitlines():
        parts = [x.strip() for x in line.split(",")]
        if len(parts) < 3:
            continue
        start = pd.to_datetime(parts[0], dayfirst=True, errors="coerce")
        state = _norm_state(parts[2])
        if pd.isna(start) or state is None:
            continue
        mine = per[per["start"] == start]
        covering = per[(per["start"] <= start) & (per["end"].isna() | (per["end"] >= start))]
        ours = covering["state"].iloc[0] if len(covering) else "no data"
        ok = len(mine) > 0 and mine["state"].iloc[0] == state
        rows.append({"Reference start": start.strftime("%d-%b-%Y"), "Reference end": parts[1],
                     "Reference trend": state,
                     "Our trend on that date": ours,
                     "Our period starts": ("same day" if len(mine) else
                                           (covering["start"].iloc[0].strftime("%d-%b-%Y") if len(covering) else "-")),
                     "Match": "✅" if ok else "❌"})
    return pd.DataFrame(rows)
