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


def regime(idx, vol=None, base_risk=1.0, rule="playbook"):
    """rule 'playbook': above a RISING 50-DMA with < 4 distribution days.
    rule 'strict': additionally requires the index to be above its 200-DMA."""
    c = idx["Close"]
    s50 = c.rolling(50).mean()
    sma50, sma200 = s50.iloc[-1], c.rolling(200).mean().iloc[-1]
    rising = bool(sma50 > s50.iloc[-11]) if len(s50.dropna()) > 11 else False
    dd = distribution_days(vol) if vol is not None else None
    n = len(dd) if dd is not None else 0
    a50, a200 = bool(c.iloc[-1] > sma50), bool(c.iloc[-1] > sma200)
    trend_ok = a50 and rising and (a200 if rule == "strict" else True)
    if trend_ok and n < 4:
        risk, label = base_risk, "CONFIRMED UPTREND"
    elif not a200:
        risk, label = 0.0, "DOWNTREND (below 200 SMA)"
    else:
        risk, label = min(0.5, base_risk), "UNDER PRESSURE"
    return dict(date=c.index[-1].date(), close=float(c.iloc[-1]), sma50=float(sma50),
                sma200=float(sma200), rising50=rising, above50=a50, above200=a200,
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
    trg = trigger_at(df, len(df) - 1)
    pead = pead_detect(df)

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
        trig1=bool(trg and trg["mode1"] and not trg["climax"]),
        trig2=bool(trg and trg["mode2"] and not trg["climax"]),
        tight=bool(trg and trg["tight"]), hist_len=len(df),
        pead_gap=round(pead["gap"], 1) if pead else np.nan,
        pead_days=pead["days"] if pead else np.nan, pead_held=bool(pead and pead["held"]),
        rvol21=round(float(today["Volume"] / prior["Volume"].tail(21).mean()), 2),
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
def size_plan(entry, stop_basis, risk_base, risk_pct, max_stop_pct=7.5, max_value=None):
    """Shares = floor(risk_base x risk% / (entry - stop)), limited by max_value (position cap)."""
    stop = max(stop_basis, entry * (1 - max_stop_pct / 100))
    rps = entry - stop
    if rps <= 0 or risk_pct <= 0:
        return dict(entry=entry, stop=stop, stop_pct=0.0, qty=0, risk_rs=0, t2=entry, t3=entry)
    cap = risk_base if max_value is None else max_value
    qty = max(0, min(math.floor(risk_base * risk_pct / 100 / rps), math.floor(cap / entry)))
    return dict(entry=round(entry, 2), stop=round(stop, 2), stop_pct=round(rps / entry * 100, 1),
                qty=qty, risk_rs=round(qty * rps), t2=round(entry + 2 * rps, 2),
                t3=round(entry + 3 * rps, 2))


# ============================== PLAYBOOK ==============================
HEAVY_SELL = 1.25     # "heavy selling" = down day on volume >= 1.25x the 50-day average


def _clv(h, l, c):
    span = h - l
    return ((c - l) - (h - c)) / span if span > 0 else 0.0


def trigger_at(df, i):
    """Layer C trigger tests for the session at integer position i."""
    hist = df.iloc[:i]
    if len(hist) < 60:
        return None
    d = df.iloc[i]
    avg50 = hist["Volume"].tail(50).mean()
    pivot = hist["High"].tail(20).max()
    clv = _clv(d["High"], d["Low"], d["Close"])
    rvol = d["Volume"] / avg50 if avg50 else np.nan
    ret = d["Close"] / hist["Close"].iloc[-1] - 1
    dry = int((hist.tail(15)["Volume"] < 0.6 * avg50).sum())
    return dict(date=df.index[i], close=float(d["Close"]), pivot=float(pivot), rvol=float(rvol),
                clv=float(clv), ret=float(ret * 100), dry_days=dry, tight=dry >= 2,
                mode1=bool(d["Close"] > pivot and rvol >= 1.5 and clv >= 0.45),
                mode2=bool(rvol >= 2.0 and clv >= 0.55 and d["Close"] >= d["Open"]),
                climax=bool(ret > 0.12 or clv <= 0))


def playbook_scan(df, turnover_div=1e7):
    n = len(df)
    c = df["Close"]
    sma50, sma200 = c.rolling(50).mean().iloc[-1], c.rolling(200).mean().iloc[-1]
    today = trigger_at(df, n - 1)
    recent = None
    for k in range(5):                                  # most recent trigger in last 5 sessions
        t = trigger_at(df, n - 1 - k)
        if t and (t["mode1"] or t["mode2"]):
            recent = dict(t, days_ago=k)
            break
    ref = recent or today
    pivot = ref["pivot"]
    prior = df.iloc[:-1]
    return dict(
        close=float(c.iloc[-1]), today=today, recent=recent, pivot=pivot,
        ext_pct=(c.iloc[-1] / pivot - 1) * 100,
        trend_ok=bool(c.iloc[-1] > sma50),
        leader=bool(sma50 > sma200) if not np.isnan(sma200) else None,
        near_high=bool(c.iloc[-1] >= 0.85 * c.tail(252).max()),
        turnover=float((prior["Close"] * prior["Volume"]).tail(50).mean() / turnover_div),
        tight=bool((recent or today)["tight"]),
        base_low=float(df["Low"].tail(20).min()),
        ema21=float(c.ewm(span=21, adjust=False).mean().iloc[-1]),
        new_listing=bool(n < 252), sessions=int(n),
        sma50=float(sma50), sma100=float(c.rolling(100).mean().iloc[-1]))


def playbook_verdict(s, min_turnover, sme, catalyst, risk_cap):
    r, notes = s["recent"], []
    if not s["trend_ok"]:
        return "AVOID - below 50-DMA", ["Trend floor failed: close is below the 50-DMA"]
    if s["turnover"] < min_turnover and not sme:
        return "AVOID - illiquid", ["Mainboard stock below the minimum daily traded value"]
    if sme:
        notes.append("SME / low-trade-count: tactical only, position capped at 5%")
    if s["turnover"] < min_turnover and sme:
        notes.append("Traded value is below the liquidity minimum: expect slippage and circuit risk")
    if r and r["climax"]:
        return "AVOID - climax candle", [f"Trigger day {r['date'].date()} was a climax (+{r['ret']:.1f}% or weak close)"]
    if r:
        mode = "high-volume breakout" if r["mode1"] else "high-CLV absorption"
        if not r["tight"]:
            status = "WATCH - trigger without a volume dry-up base"
        elif s["ext_pct"] > 5:
            status = "EXTENDED - wait for a pullback toward the pivot"
        else:
            status = "ENTRY SIGNAL"
        notes.append(f"{mode} on {r['date'].date()} ({r['days_ago']} sessions ago): "
                     f"RVOL {r['rvol']:.1f}x, CLV {r['clv']:.2f}")
    elif s["tight"] and -5 <= s["ext_pct"] <= 0:
        status = f"SETUP - set alert above pivot {s['pivot']:,.2f}"
    else:
        status = "NO SETUP"
    if status == "ENTRY SIGNAL" and catalyst == "None":
        status = "TECHNICAL SIGNAL - confirm a catalyst first"
        notes.append("Playbook needs at least one catalyst (CANSLIM, PEAD, demerger, bulk/block deal)")
    if risk_cap <= 0 and (status.startswith("ENTRY") or status.startswith("TECHNICAL")):
        status += " (regime blocks: 0% risk)"
    return status, notes


def playbook_plan(df, s, total_equity, risk_pct, max_stop_pct, sleeve_cap, pos_cap_pct, sme,
                  horizon, cash_left=None):
    """Risk is measured on TOTAL portfolio equity. Position value is capped by a % of the
    active sleeve and by the cash still deployable inside it."""
    pivot, close = s["pivot"], s["close"]
    t1, t2, t3 = min(close, pivot), max(pivot * 1.001, min(close, pivot * 1.05)), pivot * 1.01
    avg = 0.40 * t1 + 0.35 * t2 + 0.25 * t3
    stop = max(s["base_low"] * 0.995, avg * (1 - max_stop_pct / 100))
    rps = avg - stop
    cap_pct = min(pos_cap_pct, 5.0) if sme else pos_cap_pct
    cap_value = sleeve_cap * cap_pct / 100
    if cash_left is not None:
        cap_value = min(cap_value, max(cash_left, 0))
    by_risk = math.floor(total_equity * risk_pct / 100 / rps) if rps > 0 and risk_pct > 0 else 0
    by_cap = math.floor(cap_value / avg) if avg > 0 else 0
    shares = max(0, min(by_risk, by_cap))
    limit = "risk budget" if by_risk <= by_cap else (
        "cash left in the sleeve" if cash_left is not None and cap_value == max(cash_left, 0)
        else f"{cap_pct:g}% position cap")
    s1, s2 = math.floor(0.40 * shares), math.floor(0.35 * shares)
    swing = horizon.startswith("Swing")
    wide = s["sma50"] if swing else s["sma100"]
    return dict(
        tranches=[("T1 - initial trigger / support hold", 40, s1, round(t1, 2),
                   "Price within 3% of the pivot, holding the 21-EMA, or the trigger candle itself"),
                  ("T2 - confirmed pivot breakout", 35, s2, round(t2, 2),
                   "Close above the pivot on >= 1.5x volume with CLV >= 0.45"),
                  ("T3 - first low-volume pullback", 25, shares - s1 - s2, round(t3, 2),
                   "Pullback on < 0.6x volume that holds above the pivot")],
        avg_entry=round(avg, 2), stop=round(stop, 2), stop_pct=round(rps / avg * 100, 1),
        shares=shares, value=round(shares * avg), value_pct=round(shares * avg / total_equity * 100, 1),
        value_pct_sleeve=round(shares * avg / sleeve_cap * 100, 1) if sleeve_cap else 0.0,
        risk_rs=round(shares * rps), risk_pct_equity=round(shares * rps / total_equity * 100, 2),
        cap_pct=cap_pct, limit=limit,
        t20=round(avg * 1.20, 2), t25=round(avg * 1.25, 2), breakeven=round(avg, 2),
        trail_primary=round(s["ema21"] if swing else s["sma50"], 2),
        trail_primary_name="21-EMA" if swing else "50-DMA",
        trail_wide=None if np.isnan(wide) else round(wide, 2),
        trail_wide_name="50-DMA" if swing else "100-DMA")


def exit_status(df, entry_price, entry_date, pivot, stop, horizon, earnings_down=None):
    """Check an open position against the 4-layer exit system."""
    sub = df.loc[pd.Timestamp(entry_date):]
    if len(sub) < 1:
        return None
    c, v = df["Close"], df["Volume"]
    swing = horizon.startswith("Swing")
    trail = c.ewm(span=21, adjust=False).mean() if swing else c.rolling(50).mean()
    avg50 = v.rolling(50).mean().shift(1)
    after = sub.iloc[1:]
    ev = []                                              # (date, text)
    low_hit = after.index[after["Low"] <= stop]
    if len(low_hit):
        ev.append((low_hit[0], f"Layer 1: hard stop {stop:,.2f} touched"))
    if pivot is not None and not np.isnan(pivot) and entry_price >= pivot:
        early = after.iloc[:5]
        fb = early.index[early["Close"] < pivot]
        if len(fb):
            ev.append((fb[0], f"Layer 1: failed breakout, closed back below pivot {pivot:,.2f}"))
    for d in after.index:
        i = c.index.get_loc(d)
        rvol = v.iloc[i] / avg50.iloc[i] if avg50.iloc[i] else np.nan
        if rvol >= 3.5 and _clv(df["High"].iloc[i], df["Low"].iloc[i], c.iloc[i]) <= -0.5:
            ev.append((d, f"Layer 4: climax reversal (RVOL {rvol:.1f}x, CLV <= -0.5)"))
            break
    for d in after.index:
        i = c.index.get_loc(d)
        if (c.iloc[i] < trail.iloc[i] and c.iloc[i] < c.iloc[i - 1]
                and v.iloc[i] >= HEAVY_SELL * avg50.iloc[i]):
            ev.append((d, f"Layer 3: close below {'21-EMA' if swing else '50-DMA'} on heavy selling volume"))
            break
    hit20 = after.index[after["High"] >= entry_price * 1.20]
    reached, exception = bool(len(hit20)), False
    if reached:
        exception = len(sub.loc[:hit20[0]]) - 1 <= 15            # within ~3 weeks
        be = after.loc[hit20[0]:].iloc[1:]
        be_hit = be.index[be["Close"] < entry_price]
        if len(be_hit):
            ev.append((be_hit[0], "Layer 2: closed below breakeven after the +20% partial"))
    if earnings_down:
        ev.append((c.index[-1], "Layer 4: net profit fell below the previous quarter (Yahoo data)"))
    ev.sort(key=lambda x: x[0])
    cur = float(c.iloc[-1])
    hold_until = pd.Timestamp(entry_date) + pd.Timedelta(days=56)
    if ev:
        action = f"EXIT - {ev[0][1]} on {ev[0][0].date()}"
    elif reached:
        if exception and c.index[-1] <= hold_until:
            action = (f"HOLD full size until {hold_until.date()} (8-week exception: +20% came within 3 weeks)")
        elif exception:
            action = (f"8-week hold ended {hold_until.date()}: sell 1/3 now if not done, "
                      "stop on the rest at breakeven")
        else:
            action = "HOLD 2/3, sell 1/3 at +20% if not done, stop at breakeven"
    else:
        action = "HOLD - no exit rule has fired"
    return dict(action=action, events=[f"{d.date()}: {t}" for d, t in ev], pnl=(cur / entry_price - 1) * 100,
                sessions=len(sub) - 1, reached20=reached, exception=exception)


def pead_detect(df, lookback=63):
    """Price-based earnings-gap proxy: most recent gap-up of 3%+ on 2x+ volume with a decent close."""
    n = len(df)
    if n < 80:
        return None
    o, c, h, l, v = (df[k].values for k in ("Open", "Close", "High", "Low", "Volume"))
    avg = df["Volume"].rolling(50).mean().shift(1).values
    for i in range(n - 1, max(n - 1 - lookback, 51), -1):
        gap = o[i] / c[i - 1] - 1
        rv = v[i] / avg[i] if avg[i] else 0
        span = h[i] - l[i]
        clv = ((c[i] - l[i]) - (h[i] - c[i])) / span if span > 0 else 0
        if gap >= 0.03 and rv >= 2.0 and clv >= 0.3:
            held = bool(l[i:].min() > c[i - 1] and c[-1] >= o[i])
            return dict(gap=gap * 100, days=n - 1 - i, vol_x=rv, held=held, date=df.index[i])
    return None
