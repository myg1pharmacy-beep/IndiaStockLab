from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
from typing import Any

import pandas as pd
import streamlit as st
from streamlit_gsheets import GSheetsConnection
from supabase import Client, create_client

LIST_KEYS: tuple[str, ...] = (
    "watchlist",
    "analyze_queue",
    "buy_list",
    "sell_list",
    "positions",
)


def _get_secret(key: str, default: Any = None) -> Any:
    if hasattr(st, "secrets") and key in st.secrets:
        return st.secrets[key]
    return os.environ.get(key, default)


@st.cache_resource
def get_supabase_client() -> Client | None:
    url = _get_secret("SUPABASE_URL")
    key = _get_secret("SUPABASE_KEY")
    if not url or not key:
        return None
    return create_client(url, key)


def get_gsheets_conn() -> GSheetsConnection | None:
    try:
        if "connections" not in st.secrets or "gsheets" not in st.secrets["connections"]:
            return None
        return st.connection("gsheets", type=GSheetsConnection)
    except Exception:
        return None


def _normalize_payload(data: Any) -> list[dict[str, Any]] | dict[str, Any] | list[Any]:
    if data is None:
        return []
    if isinstance(data, pd.DataFrame):
        return data.to_dict(orient="records")
    return data


def _load_supabase(list_name: str) -> Any | None:
    client = get_supabase_client()
    if client is None:
        return None
    res = (
        client.table("app_state")
        .select("data")
        .eq("list_name", list_name)
        .limit(1)
        .execute()
    )
    if res.data:
        return res.data[0].get("data")
    return None


def _save_supabase(list_name: str, data: Any) -> None:
    client = get_supabase_client()
    if client is None:
        raise RuntimeError("Supabase secrets not configured.")
    payload = _normalize_payload(data)
    client.table("app_state").upsert(
        {
            "list_name": list_name,
            "data": payload,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        },
        on_conflict="list_name",
    ).execute()


def _load_gsheets(list_name: str) -> Any | None:
    conn = get_gsheets_conn()
    if conn is None:
        return None
    df = conn.read(worksheet=list_name, ttl=0)
    if df is None or df.empty:
        return []
    if "payload_json" in df.columns:
        raw = df.iloc[0]["payload_json"]
        if isinstance(raw, str) and raw.strip():
            return json.loads(raw)
        return []
    return df.to_dict(orient="records")


def _save_gsheets(list_name: str, data: Any) -> None:
    conn = get_gsheets_conn()
    if conn is None:
        raise RuntimeError("Google Sheets connection secrets not configured.")
    payload = _normalize_payload(data)
    df = pd.DataFrame([{"payload_json": json.dumps(payload, default=str)}])
    conn.update(worksheet=list_name, data=df)
    st.cache_data.clear()


def load_list(list_name: str, default: Any = None, prefer: str = "supabase") -> tuple[Any, str]:
    """Load a list from primary backend with automatic fallback.

    Returns (data, source) where source is 'supabase', 'gsheets', or 'default'.
    """
    if default is None:
        default = []

    order = ("supabase", "gsheets") if prefer == "supabase" else ("gsheets", "supabase")
    for backend in order:
        try:
            if backend == "supabase":
                data = _load_supabase(list_name)
                if data is not None:
                    return data, "supabase"
            else:
                data = _load_gsheets(list_name)
                if data is not None:
                    return data, "gsheets"
        except Exception as exc:
            st.warning(f"{backend} read failed for `{list_name}`: {exc}")

    return default, "default"


def save_list(list_name: str, data: Any, mirror_sheets: bool = True) -> dict[str, str]:
    """Save to Supabase and optionally mirror to Google Sheets on explicit save."""
    status = {"supabase": "skipped", "gsheets": "skipped"}

    try:
        _save_supabase(list_name, data)
        status["supabase"] = "ok"
    except Exception as exc:
        status["supabase"] = f"error: {exc}"

    if mirror_sheets:
        try:
            _save_gsheets(list_name, data)
            status["gsheets"] = "ok"
        except Exception as exc:
            status["gsheets"] = f"error: {exc}"

    return status


def sync_supabase_to_sheets() -> dict[str, str]:
    results: dict[str, str] = {}
    for key in LIST_KEYS:
        data, _ = load_list(key, default=[], prefer="supabase")
        try:
            _save_gsheets(key, data)
            results[key] = "ok"
        except Exception as exc:
            results[key] = f"error: {exc}"
    return results


def log_friction(category: str, notes: str, ticker: str = "") -> dict[str, str]:
    entry = {
        "logged_at": datetime.now(timezone.utc).isoformat(),
        "category": category,
        "ticker": ticker.strip().upper(),
        "notes": notes.strip(),
    }
    status = {"supabase": "skipped", "gsheets": "skipped"}

    client = get_supabase_client()
    if client is not None:
        try:
            client.table("live_friction_log").insert(entry).execute()
            status["supabase"] = "ok"
        except Exception as exc:
            status["supabase"] = f"error: {exc}"

    conn = get_gsheets_conn()
    if conn is not None:
        try:
            existing = _load_gsheets("friction_log") or []
            if not isinstance(existing, list):
                existing = []
            existing.append(entry)
            _save_gsheets("friction_log", existing)
            status["gsheets"] = "ok"
        except Exception as exc:
            status["gsheets"] = f"error: {exc}"

    return status


def verify_password(candidate: str) -> bool:
    expected = _get_secret("APP_PASSWORD")
    if not expected:
        # Fail closed if APP_PASSWORD is missing in production
        return False
    return hmac.compare_digest(
        hashlib.sha256(candidate.encode("utf-8")).hexdigest(),
        hashlib.sha256(str(expected).encode("utf-8")).hexdigest(),
    )
