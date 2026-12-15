"""DataForSEO Google Hotel Searches (Live-Route).

Zwei Modi: direkt mit Basic-Auth (DATAFORSEO_LOGIN/_PASSWORD) oder über treg
(TREG_TOKEN, Endpoint https://treg.to/call/dataforseo/...). Der Parser ist
defensiv gegen Feldnamen-Varianten — die Live-Antwort ist die Wahrheit,
deshalb werden Preise aus mehreren möglichen Feldern gezogen.
"""
import base64

import httpx

from ..config import secrets
from .base import Offer, ProviderError, extract_number

DIRECT_URL = "https://api.dataforseo.com/v3/business_data/google/hotel_searches/live"
TREG_URL = "https://treg.to/call/dataforseo/business_data/google/hotel_searches/live"


def _task(cfg: dict, dest: dict, w: dict) -> dict:
    return {
        "keyword": "Hotel",
        "location_name": dest.get("location_name") or dest["name"],
        "language_code": "de" if cfg.get("currency") == "EUR" else "en",
        "check_in": w["checkin"],
        "check_out": w["checkout"],
        "currency": cfg.get("currency", "EUR"),
        "adults": int(cfg.get("adults", 2)),
        "depth": 18,
        "sort_by": "lowest_price",
        "min_rating": float(cfg.get("min_rating", 7.5)),
    }


def _price_of(item: dict) -> float | None:
    price = item.get("price")
    if isinstance(price, dict):
        for k in ("lower_price", "daily_price", "price", "value"):
            n = extract_number(price.get(k))
            if n is not None:
                return n
    for k in ("price_per_night", "nightly_price", "daily_price"):
        n = extract_number(item.get(k))
        if n is not None:
            return n
    return None


def parse_items(payload: dict, dest_name: str, w: dict, cfg: dict, source: str) -> list[Offer]:
    offers: list[Offer] = []
    try:
        items = payload["tasks"][0]["result"][0]["items"]
    except Exception:
        return offers
    for item in items:
        if not isinstance(item, dict):
            continue
        title = item.get("title") or item.get("name") or ""
        nightly = _price_of(item)
        if not title or nightly is None:
            continue
        rating_obj = item.get("rating") or {}
        rating = extract_number(rating_obj.get("value")) if isinstance(rating_obj, dict) else extract_number(rating_obj)
        if rating is not None and rating <= 5:  # 5er-Skala auf 10 hochrechnen
            rating = round(rating * 2, 1)
        stars = extract_number(item.get("stars") or item.get("hotel_class"))
        amenities = item.get("amenities") or []
        free_cancel = bool(item.get("free_cancellation")) or "free_cancellation" in amenities
        offers.append(Offer(
            source=source,
            destination=dest_name,
            hotel=str(title)[:140],
            nightly_price=round(nightly, 2),
            total_price=round(nightly * int(cfg.get("stay_nights", 3)), 2),
            currency=cfg.get("currency", "EUR"),
            rating=rating, stars=stars, free_cancellation=free_cancel,
            url=item.get("url") or item.get("booking_link") or "",
            checkin=w["checkin"], checkout=w["checkout"],
            price_basis="per_night",
        ))
    return offers


class DataForSeoProvider:
    name = "dataforseo"

    def __init__(self, post=None):
        self._post = post  # callable(url, headers, json) -> dict, für Tests

    def search(self, cfg: dict, windows: list[dict]) -> list[Offer]:
        s = secrets()
        offers: list[Offer] = []
        for w in windows:
            task = _task(cfg, w["destination"], w)
            if s["dataforseo_login"] and s["dataforseo_password"]:
                url = DIRECT_URL
                token = base64.b64encode(f"{s['dataforseo_login']}:{s['dataforseo_password']}".encode()).decode()
                headers = {"Authorization": f"Basic {token}", "Content-Type": "application/json"}
                source = "dataforseo"
            elif s["treg_token"]:
                url = TREG_URL
                headers = {"X-Treg-Token": s["treg_token"], "Content-Type": "application/json"}
                source = "dataforseo@treg"
            else:
                raise ProviderError("Keine DataForSEO-Creds (DATAFORSEO_* oder TREG_TOKEN)")
            if self._post:
                payload = self._post(url, headers, [task])
            else:
                r = httpx.post(url, headers=headers, json=[task], timeout=60)
                r.raise_for_status()
                payload = r.json()
            offers.extend(parse_items(payload, w["destination"]["name"], w, cfg, source))
        return offers
