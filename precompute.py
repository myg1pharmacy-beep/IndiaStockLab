"""Once-daily precompute runner (run via Windows Task Scheduler or GitHub Actions).

Writes daily scan snapshots to Supabase so Streamlit Cloud never hits live Yahoo rate limits.
"""

from datetime import date, datetime, timezone
import os
import time
from typing import Iterable

from supabase import create_client
import yfinance as yf


def chunked(items: list[str], size: int) -> Iterable[list[str]]:
    for i in range(0, len(items), size):
        yield items[i : i + size]


def fetch_snapshot(tickers: list[str], batch_size: int = 25, sleep_sec: float = 1.5) -> list[dict]:
    rows: list[dict] = []
    for batch in chunked(tickers, batch_size):
        data = yf.download(batch, period="6mo", interval="1d", group_by="ticker", threads=False, progress=False)
        for t in batch:
            try:
                df = data[t] if len(batch) > 1 else data
                if df is None or df.empty:
                    rows.append({"ticker": t, "status": "missing"})
                    continue
                close = df["Close"].dropna()
                last_close = float(close.iloc[-1]) if len(close) else None
                rows.append({"ticker": t, "status": "ok", "last_close": last_close, "bars": len(close)})
            except Exception as exc:
                rows.append({"ticker": t, "status": "error", "error": str(exc)})
        time.sleep(sleep_sec)
    return rows


def main() -> None:
    url = os.environ["SUPABASE_URL"]
    key = os.environ["SUPABASE_KEY"]
    client = create_client(url, key)

    tickers_env = os.environ.get("SCAN_TICKERS", "^NSEI,^CNX500,^GSPC,^IXIC")
    tickers = [x.strip() for x in tickers_env.split(",") if x.strip()]

    payload = fetch_snapshot(tickers)
    client.table("daily_scan_snapshot").upsert(
        {
            "scan_date": date.today().isoformat(),
            "market": os.environ.get("SCAN_MARKET", "MIXED"),
            "payload": payload,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        },
        on_conflict="scan_date,market",
    ).execute()
    print(f"Upserted {len(payload)} tickers for {date.today().isoformat()}")


if __name__ == "__main__":
    main()
