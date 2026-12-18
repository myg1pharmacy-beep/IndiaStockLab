"""Fundamental half of the Screener.in CANSLIM query, computed from Yahoo Finance quarterly
statements. Data on Yahoo can be partial for Indian companies, so every test is True / False /
None (None = Yahoo did not give enough data to decide). No Streamlit imports."""
import pandas as pd
import yfinance as yf


def _row(df, names):
    for n in names:
        if n in df.index:
            return df.loc[n]
    return None


def _yoy(s, n):
    """Latest quarter / same quarter a year earlier (needs 5 quarters, positive base)."""
    if s is None or n < 5:
        return None
    a, b = s.iloc[0], s.iloc[4]
    if pd.isna(a) or pd.isna(b) or b <= 0:
        return None
    return float(a / b)


def get_fundamentals(ticker):
    out = dict(ticker=ticker, quarters=0, eps_yoy=None, sales_yoy=None, np_qoq=None,
               roe=None, mcap=None, eps_proxy=False, note="")
    t = yf.Ticker(ticker)
    try:
        qi = t.quarterly_income_stmt
    except Exception as e:
        out["note"] = f"Yahoo fetch failed ({type(e).__name__})"
        qi = None
    if qi is not None and not qi.empty:
        qi = qi.loc[:, sorted(qi.columns, reverse=True)]            # latest quarter first
        n = qi.shape[1]
        out["quarters"] = n
        sales = _row(qi, ["Total Revenue", "Operating Revenue"])
        ni = _row(qi, ["Net Income", "Net Income Common Stockholders"])
        eps = _row(qi, ["Diluted EPS", "Basic EPS"])
        out["sales_yoy"] = _yoy(sales, n)
        e = _yoy(eps, n)
        if e is None:
            e = _yoy(ni, n)                                          # fall back to net profit
            out["eps_proxy"] = e is not None
        out["eps_yoy"] = e
        if ni is not None and n >= 2 and pd.notna(ni.iloc[0]) and pd.notna(ni.iloc[1]):
            out["np_qoq"] = bool(ni.iloc[0] > ni.iloc[1])
        if n < 5 and not out["note"]:
            out["note"] = f"Yahoo gave {n} quarters; year-on-year needs 5"
    elif not out["note"]:
        out["note"] = "No quarterly statements on Yahoo"
    try:
        out["mcap"] = float(t.fast_info["market_cap"])
    except Exception:
        pass
    try:
        info = t.info
        r = info.get("returnOnEquity")
        out["roe"] = float(r) * 100 if r is not None else None
        if out["mcap"] is None and info.get("marketCap"):
            out["mcap"] = float(info["marketCap"])
    except Exception:
        pass
    return out


def evaluate(f, min_mcap, mcap_div, eps_min=1.25, sales_min=1.20, roe_min=17.0):
    tests = dict(
        eps=None if f["eps_yoy"] is None else f["eps_yoy"] > eps_min,
        sales=None if f["sales_yoy"] is None else f["sales_yoy"] > sales_min,
        profit_qoq=f["np_qoq"],
        roe=None if f["roe"] is None else f["roe"] > roe_min,
        mcap=None if f["mcap"] is None else f["mcap"] / mcap_div > min_mcap)
    vals = list(tests.values())
    verified = sum(v is not None for v in vals)
    if any(v is False for v in vals):
        result = "FAIL"
    elif verified == 5:
        result = "PASS"
    elif verified >= 3:
        result = f"PARTIAL ({verified}/5 verified)"
    else:
        result = "NO DATA"
    note = f["note"] + (" | EPS proxied by net profit" if f["eps_proxy"] else "")
    return dict(tests=tests, result=result, verified=verified, note=note.strip(" |"),
                eps_pct=None if f["eps_yoy"] is None else (f["eps_yoy"] - 1) * 100,
                sales_pct=None if f["sales_yoy"] is None else (f["sales_yoy"] - 1) * 100,
                roe=f["roe"], mcap_u=None if f["mcap"] is None else f["mcap"] / mcap_div)


INFO_KEYS = ["longName", "shortName", "sector", "industry", "longBusinessSummary", "website", "marketCap", "trailingPE",
             "forwardPE", "priceToBook", "beta", "dividendYield", "returnOnEquity", "debtToEquity", "profitMargins",
             "heldPercentInstitutions", "heldPercentInsiders", "sharesOutstanding", "averageVolume",
             "fiftyTwoWeekHigh", "fiftyTwoWeekLow", "currency"]


def _table(stmt):
    """Latest period first; rows are periods, columns Sales / Net profit / EPS."""
    if stmt is None or getattr(stmt, "empty", True):
        return None
    stmt = stmt.loc[:, sorted(stmt.columns, reverse=True)]
    rows = {}
    for lab, names in (("Sales", ["Total Revenue", "Operating Revenue"]),
                       ("Net profit", ["Net Income", "Net Income Common Stockholders"]),
                       ("EPS", ["Diluted EPS", "Basic EPS"])):
        r = _row(stmt, names)
        if r is not None:
            rows[lab] = pd.to_numeric(r, errors="coerce")
    if not rows:
        return None
    df = pd.DataFrame(rows)
    df.index = pd.to_datetime(df.index)
    return df


def add_growth(df, yoy_lag, qoq=False):
    """Adds year-on-year (and optionally quarter-on-quarter) growth columns; the base must be positive."""
    out = df.copy()
    for c in list(df.columns):
        base = df[c].shift(-yoy_lag)
        g = (df[c] / base - 1) * 100
        out[f"{c} YoY %"] = g.where(base > 0)
        if qoq:
            b1 = df[c].shift(-1)
            out[f"{c} QoQ %"] = ((df[c] / b1 - 1) * 100).where(b1 > 0)
    return out


def financial_tables(ticker):
    t = yf.Ticker(ticker)
    try:
        info = t.info or {}
    except Exception:
        info = {}
    out = dict(info={k: info.get(k) for k in INFO_KEYS}, quarterly=None, annual=None)
    for key, attr in (("quarterly", "quarterly_income_stmt"), ("annual", "income_stmt")):
        try:
            out[key] = _table(getattr(t, attr))
        except Exception:
            out[key] = None
    return out
