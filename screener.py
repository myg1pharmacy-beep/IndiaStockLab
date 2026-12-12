"""Reads a Screener.in export (.xlsx or .csv) and works out NSE symbols. No Streamlit imports."""
import re
import pandas as pd

SYM_COLS = ("nse code", "nse symbol", "symbol", "ticker", "nse")
NAME_COLS = ("name", "company", "company name")


def norm(s):
    s = re.sub(r"[^a-z0-9 ]", " ", str(s).lower())
    s = re.sub(r"\b(ltd|limited|pvt|private|inc|corp|corporation|co|company)\b", " ", s)
    return " ".join(s.split())


def _slug(text):
    m = re.search(r"/company/([^/\"]+)/", str(text or ""))
    return m.group(1).upper() if m else None


def read_rows(file_obj, filename):
    """Returns a list of dicts: name, slug (from hyperlink), symbol (from a code column)."""
    rows = []
    if filename.lower().endswith((".xlsx", ".xlsm")):
        import openpyxl
        ws = openpyxl.load_workbook(file_obj).active
        hdr = ncol = None
        for r in ws.iter_rows(min_row=1, max_row=15):
            vals = [str(c.value).strip().lower() if c.value is not None else "" for c in r]
            if any(v in NAME_COLS for v in vals):
                hdr, ncol = r[0].row, next(i for i, v in enumerate(vals) if v in NAME_COLS)
                scol = next((i for i, v in enumerate(vals) if v in SYM_COLS), None)
                break
        if hdr is None:
            return rows
        for r in ws.iter_rows(min_row=hdr + 1):
            cell = r[ncol]
            if cell.value in (None, ""):
                continue
            link = getattr(cell.hyperlink, "target", None) if cell.hyperlink else None
            val = str(cell.value)
            nm = re.sub(r'^=HYPERLINK\(".*?",\s*"(.*)"\)$', r"\1", val) if val.startswith("=") else val
            sym = str(r[scol].value).strip().upper() if scol is not None and r[scol].value else None
            rows.append(dict(name=nm, slug=_slug(link) or _slug(val), symbol=sym))
    else:
        df = pd.read_csv(file_obj)
        cols = {str(c).strip().lower(): c for c in df.columns}
        sc = next((cols[k] for k in SYM_COLS if k in cols), None)
        nc = next((cols[k] for k in NAME_COLS if k in cols), None)
        for _, r in df.iterrows():
            nm = str(r[nc]) if nc is not None and pd.notna(r[nc]) else ""
            sym = str(r[sc]).strip().upper() if sc is not None and pd.notna(r[sc]) else None
            if nm or sym:
                rows.append(dict(name=nm, slug=None, symbol=sym))
    return rows


def clean_symbol(s):
    return str(s).strip().upper().replace("NSE:", "").replace(".NS", "") if s else None


def resolve(rows, universe=None, search_fn=None, max_search=60):
    """Returns (symbols, verify, unmatched). `verify` = matched by name search, check them."""
    lut = {}
    if universe is not None and len(universe):
        lut = {norm(c): s for c, s in zip(universe["Company"], universe["Symbol"])}
    syms, verify, unmatched, searched = [], [], [], 0
    for r in rows:
        s = clean_symbol(r.get("symbol"))
        if not s and r.get("slug") and not r["slug"].isdigit():
            s = r["slug"]
        if not s:
            s = lut.get(norm(r.get("name", "")))
        if not s and search_fn and searched < max_search:
            searched += 1
            s = search_fn(r.get("name", ""))
            if s:
                verify.append(f"{r['name']} -> {s}")
        if s:
            syms.append(s)
        else:
            unmatched.append(r.get("name", "?"))
    return list(dict.fromkeys(syms)), verify, unmatched
