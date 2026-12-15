"""SerpApi Google Hotels (optional, SERPAPI_KEY). Für die Verifikation
einzelner Finalisten gedacht — teurer pro Call als DataForSEO.
"""
import httpx

from ..config import secrets
from .base import Offer, ProviderError, extract_number


def _nightly(entry: dict) -> float | None:
    for k in ("rate_per_night", "price_per_night", "total_rate", "price"):
        n = extract_number(entry.get(k))
        if n is not None:
            return n
    return None


def parse_payload(payload: dict, dest_name: str, w: dict, cfg: dict) -> list[Offer]:
    offers: list[Offer] = []
    entries = []
    for key in ("properties", "ads"):
        v = payload.get(key)
        if isinstance(v, list):
            entries.extend(v)
    for e in entries:
        if not isinstance(e, dict):
            continue
        name = e.get("name") or e.get("title") or ""
        nightly = _nightly(e)
        if not name or nightly is None:
            continue
        rating = extract_number(e.get("overall_rating") or e.get("rating"))
        stars = extract_number(e.get("hotel_class") or e.get("stars"))
        offers.append(Offer(
            source="serpapi",
            destination=dest_name,
            hotel=str(name)[:140],
            nightly_price=round(nightly, 2),
            total_price=round(nightly * int(cfg.get("stay_nights", 3)), 2),
            currency=cfg.get("currency", "EUR"),
            rating=rating, stars=stars,
            free_cancellation=bool(e.get("free_cancellation")),
            url=e.get("link") or "",
            checkin=w["checkin"], checkout=w["checkout"],
            price_basis="per_night",
        ))
    return offers


class SerpApiProvider:
    name = "serpapi"

    def __init__(self, get=None):
        self._get = get  # callable(params) -> dict, für Tests

    def search(self, cfg: dict, windows: list[dict]) -> list[Offer]:
        key = secrets()["serpapi_key"]
        if not key:
            raise ProviderError("SERPAPI_KEY fehlt")
        offers: list[Offer] = []
        for w in windows:
            params = {
                "engine": "google_hotels",
                "q": f"{w['destination']['name']} hotels",
                "check_in_date": w["checkin"],
                "check_out_date": w["checkout"],
                "adults": int(cfg.get("adults", 2)),
                "currency": cfg.get("currency", "EUR"),
                "gl": "de", "hl": "de",
                "api_key": key,
            }
            if self._get:
                payload = self._get(params)
            else:
                r = httpx.get("https://serpapi.com/search.json", params=params, timeout=60)
                r.raise_for_status()
                payload = r.json()
            offers.extend(parse_payload(payload, w["destination"]["name"], w, cfg))
        return offers
