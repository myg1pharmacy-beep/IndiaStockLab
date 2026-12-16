"""Tiny JSON persistence for watchlists, recent stocks, positions, research snapshots and
market-direction history. No Streamlit imports. One file, atomic writes."""
import copy
import datetime as dt
import json
import os
import tempfile

PATH = os.environ.get("MARKET_LAB_DATA", os.path.join("data", "user_data.json"))
KEYS = dict(settings={}, watchlist=[], recent=[], positions=[], snapshots=[], regime_log=[], links=[])
MAX_RECENT, MAX_SNAPSHOTS, MAX_REGIME = 60, 40, 800


def _now():
    return dt.datetime.now().isoformat(timespec="minutes")


def load(path=None):
    out = copy.deepcopy(KEYS)
    try:
        with open(path or PATH) as f:
            data = json.load(f)
        for k in KEYS:
            if k in data and isinstance(data[k], type(KEYS[k])):
                out[k] = data[k]
    except Exception:
        pass
    return out


def save(db, path=None):
    p = path or PATH
    try:
        os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(p) or ".", suffix=".tmp")
        with os.fdopen(fd, "w") as f:
            json.dump(db, f, default=str)
        os.replace(tmp, p)
        return True
    except Exception:
        return False


def export_bytes(db):
    return json.dumps(db, default=str, indent=1).encode()


def import_bytes(b):
    data = json.loads(b)
    out = copy.deepcopy(KEYS)
    for k in KEYS:
        if k in data and isinstance(data[k], type(KEYS[k])):
            out[k] = data[k]
    return out


def add_recent(db, market, symbol, move=True):
    """Returns True if the list changed. move=False keeps the order of already-listed symbols."""
    symbol = symbol.upper()
    rec = db["recent"]
    idx = next((i for i, r in enumerate(rec) if r["market"] == market and r["symbol"] == symbol), None)
    if idx is not None and (not move or idx == 0):
        return False
    if idx is not None:
        rec.pop(idx)
    rec.insert(0, dict(market=market, symbol=symbol, viewed=_now()))
    del rec[MAX_RECENT:]
    return True


def add_watch(db, market, symbol, note=""):
    symbol = symbol.upper()
    if any(w["market"] == market and w["symbol"] == symbol for w in db["watchlist"]):
        return False
    db["watchlist"].append(dict(market=market, symbol=symbol, added=_now(), note=note))
    return True


def remove_watch(db, market, symbols):
    keep = [w for w in db["watchlist"] if not (w["market"] == market and w["symbol"] in set(symbols))]
    changed = len(keep) != len(db["watchlist"])
    db["watchlist"] = keep
    return changed


def log_regime(db, market, rows):
    """One entry per market per day (replaced if logged again the same day)."""
    day = dt.date.today().isoformat()
    log = db["regime_log"]
    new = dict(date=day, market=market, rows=rows)
    for i, e in enumerate(log):
        if e["date"] == day and e["market"] == market:
            if e["rows"] == rows:
                return False
            log[i] = new
            return True
    log.append(new)
    del log[:-MAX_REGIME]
    return True


def add_snapshot(db, kind, market, meta, records):
    db["snapshots"].append(dict(id=_now() + "|" + kind, when=_now(), kind=kind, market=market,
                                meta=meta, records=records))
    del db["snapshots"][:-MAX_SNAPSHOTS]
