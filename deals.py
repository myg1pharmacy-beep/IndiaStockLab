"""Reads NSE bulk-deal / block-deal downloads (CSV or Excel) and summarises BUY activity."""
import pandas as pd


def read_deals(file_obj, filename):
    df = pd.read_excel(file_obj) if filename.lower().endswith((".xlsx", ".xls")) else pd.read_csv(file_obj)
    df.columns = [str(c).strip() for c in df.columns]
    low = {c: c.lower() for c in df.columns}

    def find(*keys):
        return next((c for c, l in low.items() if all(k in l for k in keys)), None)
    sym, side = find("symbol"), find("buy")
    qty, px, client = find("quantity"), find("price"), find("client")
    if not (sym and side and qty and px):
        raise ValueError("Expected columns for symbol, buy/sell, quantity and price")
    out = pd.DataFrame({
        "symbol": df[sym].astype(str).str.strip().str.upper(),
        "client": df[client].astype(str) if client else "",
        "side": df[side].astype(str).str.strip().str.upper(),
        "qty": pd.to_numeric(df[qty].astype(str).str.replace(",", ""), errors="coerce"),
        "price": pd.to_numeric(df[px].astype(str).str.replace(",", ""), errors="coerce")})
    out = out[out["side"].str.startswith("B")].dropna(subset=["qty", "price"])
    out["value"] = out["qty"] * out["price"]
    return out


def summarize(deals):
    if deals.empty:
        return pd.DataFrame(columns=["symbol", "qty", "value", "buyers"])
    g = deals.groupby("symbol").agg(qty=("qty", "sum"), value=("value", "sum"),
                                    buyers=("client", lambda s: ", ".join(sorted(set(s))[:3]))).reset_index()
    return g
