"""Konfiguration: Defaults + JSON in DATA_DIR + Secrets nur aus Env."""
import json
import os
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent

DEFAULT_DESTINATIONS = [
    {"name": "Prag", "aliases": ["prag", "prague"], "location_name": "Prague,Prague,Czech Republic", "base_nightly_eur": 85},
    {"name": "Wien", "aliases": ["wien", "vienna"], "location_name": "Vienna,Vienna,Austria", "base_nightly_eur": 110},
    {"name": "Budapest", "aliases": ["budapest"], "location_name": "Budapest,Budapest,Hungary", "base_nightly_eur": 80},
    {"name": "Krakau", "aliases": ["krakau", "krakow"], "location_name": "Krakow,Lesser Poland,Poland", "base_nightly_eur": 75},
    {"name": "Gardasee", "aliases": ["gardasee", "garda"], "location_name": "Lake Garda,Trentino-South Tyrol,Italy", "base_nightly_eur": 120},
    {"name": "Mallorca", "aliases": ["mallorca", "palma"], "location_name": "Mallorca,Balearic Islands,Spain", "base_nightly_eur": 130},
    {"name": "Teneriffa", "aliases": ["teneriffa", "tenerife"], "location_name": "Tenerife,Canary Islands,Spain", "base_nightly_eur": 140},
    {"name": "Istanbul", "aliases": ["istanbul"], "location_name": "Istanbul,Istanbul,Turkiye", "base_nightly_eur": 95},
    {"name": "Kopenhagen", "aliases": ["kopenhagen", "copenhagen"], "location_name": "Copenhagen,Capital Region,Denmark", "base_nights_eur": 150, "base_nightly_eur": 150},
    {"name": "Nordsee", "aliases": ["nordsee", "cuxhaven", "borkum"], "location_name": "Cuxhaven,Lower Saxony,Germany", "base_nightly_eur": 105},
]

DEFAULT_CONFIG = {
    "destinations": DEFAULT_DESTINATIONS,
    "stay_nights": 3,
    "adults": 2,
    "children_ages": [],
    "currency": "EUR",
    "min_rating": 7.5,
    "offset_days": [7, 14, 21, 35, 49],
    "max_windows_per_scan": 24,
    "scan_interval_hours": 24,
    "notify_min_discount_pct": 20.0,
    "notify_min_score": 75.0,
    "rss_max_items_per_feed": 40,
}


def data_dir() -> Path:
    p = Path(os.environ.get("REISERADAR_DATA_DIR", str(APP_DIR / "data")))
    p.mkdir(parents=True, exist_ok=True)
    return p


def config_path() -> Path:
    return data_dir() / "config.json"


def load_config() -> dict:
    cfg = {**DEFAULT_CONFIG}
    p = config_path()
    if p.exists():
        try:
            stored = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(stored, dict):
                cfg.update(stored)
        except Exception:
            pass
    return cfg


def save_config(cfg: dict) -> None:
    safe = {k: cfg[k] for k in DEFAULT_CONFIG if k in cfg}
    config_path().write_text(json.dumps(safe, indent=2, ensure_ascii=False), encoding="utf-8")


def secrets() -> dict:
    return {
        "dataforseo_login": os.environ.get("DATAFORSEO_LOGIN", ""),
        "dataforseo_password": os.environ.get("DATAFORSEO_PASSWORD", ""),
        "treg_token": os.environ.get("TREG_TOKEN", ""),
        "serpapi_key": os.environ.get("SERPAPI_KEY", ""),
        "telegram_bot_token": os.environ.get("TELEGRAM_BOT_TOKEN", ""),
        "telegram_chat_id": os.environ.get("TELEGRAM_CHAT_ID", ""),
        "api_token": os.environ.get("REISERADAR_API_TOKEN", ""),
    }


def provider_status() -> dict:
    s = secrets()
    demo = os.environ.get("REISERADAR_DEMO_MODE", "") == "1"
    return {
        "demo": demo,
        "rss": True,
        "dataforseo_direct": bool(s["dataforseo_login"] and s["dataforseo_password"]),
        "dataforseo_via_treg": bool(s["treg_token"]),
        "serpapi": bool(s["serpapi_key"]),
        "telegram": bool(s["telegram_bot_token"] and s["telegram_chat_id"]),
        "api_token_required": bool(s["api_token"]),
    }


def port() -> int:
    try:
        return int(os.environ.get("REISERADAR_PORT", "8795"))
    except ValueError:
        return 8795
