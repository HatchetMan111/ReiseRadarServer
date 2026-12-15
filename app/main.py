"""ReiseRadar – täglicher Hotel-Deal-Radar (FastAPI).

Scan-Ablauf: Fenster (Ziel × flexible Daten) an Provider geben → Angebote
mit Baseline-Score in SQLite schreiben → Top-Deals im Dashboard →
optionale Telegram-Nachricht nur bei echten Ausreißern.
"""
import os
import threading
import time
from collections import Counter
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import notify
from .config import DEFAULT_CONFIG, data_dir, load_config, port, provider_status, save_config, secrets
from .db import Store
from .providers import build_providers
from .scoring import score_offer

VERSION = "0.1.0"
APP_PKG_DIR = Path(__file__).resolve().parent
STORE = Store(data_dir() / "deals.db")
SCAN_LOCK = threading.Lock()


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def build_windows(cfg: dict) -> list[dict]:
    today = date.today()
    offsets = list(cfg.get("offset_days") or [14])
    # Rotation nach Tagesdatum: jeder Scan nimmt andere Fenster (Kostenbremse)
    rot = today.timetuple().tm_yday % len(offsets)
    offsets = offsets[rot:] + offsets[:rot]
    dests = list(cfg.get("destinations") or [])
    drot = today.timetuple().tm_yday % max(1, len(dests))
    dests = dests[drot:] + dests[:drot]
    stay = int(cfg.get("stay_nights", 3))
    windows: list[dict] = []
    for dest in dests:
        for off in offsets[:2]:
            ci = today + timedelta(days=int(off))
            windows.append({
                "destination": dest,
                "checkin": ci.isoformat(),
                "checkout": (ci + timedelta(days=stay)).isoformat(),
            })
    cap = int(cfg.get("max_windows_per_scan", 24))
    return windows[:cap] if cap > 0 else windows


def run_scan(trigger: str = "manual") -> dict:
    if not SCAN_LOCK.acquire(blocking=False):
        return {"status": "busy"}
    try:
        return _run_scan_locked(trigger)
    finally:
        SCAN_LOCK.release()


def _run_scan_locked(trigger: str) -> dict:
    started = now_iso()
    scan_id = STORE.start_scan(started, trigger)
    cfg = load_config()
    stats: dict = {"providers": {}, "errors": [], "offers": 0}
    try:
        windows = build_windows(cfg)
        api_windows = windows[: int(cfg.get("max_windows_per_scan", 24))]
        all_offers = []
        for provider in build_providers():
            use_windows = api_windows if provider.name in ("dataforseo", "serpapi") else windows
            try:
                found = provider.search(cfg, use_windows)
                stats["providers"][provider.name] = len(found)
                all_offers.extend(found)
            except Exception as e:  # ein Provider-Fehler darf den Scan nicht killen
                stats["providers"][provider.name] = 0
                stats["errors"].append(f"{provider.name}: {type(e).__name__}: {e}")
        since = (date.today() - timedelta(days=90)).isoformat()
        rows = []
        for o in all_offers:
            median, samples = STORE.baseline(o.destination, since)
            baseline = median if samples >= 3 else (
                float(o.destination and next(
                    (d.get("base_nightly_eur") for d in cfg.get("destinations", [])
                     if d.get("name") == o.destination), 0) or 0) or None)
            discount, score = score_offer(o.nightly_price, baseline, o.rating, o.free_cancellation)
            d = o.to_dict()
            d.update({
                "scan_id": scan_id, "seen_at": started,
                "baseline_price": baseline, "baseline_samples": samples,
                "discount_pct": discount, "score": score,
                "raw_json": "{}",
            })
            rows.append(d)
        STORE.insert_offers(scan_id, started, rows)
        stats["offers"] = len(rows)
        stats["by_source"] = dict(Counter(r["source"] for r in rows))
        top = STORE.top_deals(scan_id, limit=10)
        stats["top_score"] = top[0]["score"] if top else None
        # Telegram-Digest nur bei echten Ausreißern (Score+Rabatt), max 1×/Tag/Angebot
        qualifying = [d for d in top
                      if (d.get("discount_pct") or 0) >= float(cfg.get("notify_min_discount_pct", 20))
                      and d["score"] >= float(cfg.get("notify_min_score", 75))
                      and not STORE.was_notified(d["offer_key"], date.today().isoformat())]
        sent = 0
        if qualifying and provider_status()["telegram"]:
            if notify.send_telegram(notify.format_digest(qualifying[:3])):
                for d in qualifying:
                    if STORE.mark_notified(d["offer_key"], date.today().isoformat(), now_iso()):
                        sent += 1
        stats["telegram_sent"] = sent
        STORE.finish_scan(scan_id, now_iso(), "done", stats)
        stats["status"] = "done"
        stats["scan_id"] = scan_id
        return stats
    except Exception as e:
        STORE.finish_scan(scan_id, now_iso(), "error", {**stats, "error": str(e)})
        return {"status": "error", "error": str(e), "scan_id": scan_id}


def _scheduler_loop() -> None:
    time.sleep(15)
    while True:
        try:
            run_scan("scheduler")
        except Exception:
            pass
        cfg = load_config()
        time.sleep(max(60, int(cfg.get("scan_interval_hours", 24)) * 3600))


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if os.environ.get("REISERADAR_AUTO_SCAN", "1") == "1":
        threading.Thread(target=_scheduler_loop, daemon=True, name="reiseradar-scheduler").start()
    yield


app = FastAPI(title="ReiseRadar", version=VERSION, lifespan=lifespan)


def require_token(request: Request) -> None:
    token = secrets()["api_token"]
    if token and request.headers.get("X-Api-Token") != token:
        raise HTTPException(status_code=401, detail="X-Api-Token fehlt/falsch (REISERADAR_API_TOKEN)")


@app.get("/api/health")
def health():
    last = STORE.last_scan()
    return {
        "status": "ok", "version": VERSION, "port": port(),
        "providers": provider_status(),
        "last_scan": last["finished_at"] if last else None,
        "last_scan_status": last["status"] if last else None,
    }


@app.get("/api/status")
def status():
    cfg = load_config()
    return {
        "version": VERSION,
        "providers": provider_status(),
        "counts": STORE.counts(),
        "last_scan": STORE.last_scan(),
        "destinations": [d.get("name") for d in cfg.get("destinations", [])],
        "windows_next_scan": len(build_windows(cfg)),
    }


@app.get("/api/config")
def get_config():
    return {"config": load_config(), "secrets_configured": {
        k: bool(v) for k, v in provider_status().items()}}


@app.put("/api/config", dependencies=[Depends(require_token)])
async def put_config(request: Request):
    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="JSON-Objekt erwartet")
    cfg = load_config()
    for k in DEFAULT_CONFIG:
        if k in body:
            cfg[k] = body[k]
    if not isinstance(cfg.get("destinations"), list) or not cfg["destinations"]:
        raise HTTPException(status_code=400, detail="destinations muss eine nicht-leere Liste sein")
    save_config(cfg)
    return {"config": load_config()}


@app.post("/api/scan", dependencies=[Depends(require_token)])
def scan():
    return run_scan("manual")


@app.get("/api/deals/top")
def top_deals(limit: int = 10):
    sid = STORE.latest_scan_id()
    return {"scan_id": sid, "deals": STORE.top_deals(sid, limit=max(1, min(limit, 50)))}


@app.get("/api/deals")
def deals(limit: int = 50, destination: str = ""):
    return {"deals": STORE.recent_offers(limit=max(1, min(limit, 200)), destination=destination)}


@app.get("/api/history")
def history(destination: str = "", limit: int = 100):
    rows = STORE.recent_offers(limit=max(1, min(limit, 500)), destination=destination)
    rows.reverse()
    return {"history": rows}


_static = APP_PKG_DIR / "static"
if _static.exists():
    app.mount("/static", StaticFiles(directory=str(_static)), name="static")


@app.get("/", include_in_schema=False)
def index():
    f = _static / "index.html"
    return FileResponse(str(f)) if f.exists() else {"name": "ReiseRadar", "version": VERSION}
