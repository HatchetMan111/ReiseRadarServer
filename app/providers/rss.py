"""RSS-Provider (keylos): Deal-Blogs als Sensor für Flash-Sales.

Getrimmtes Feed-Set (aus dem Walkabout-Test): fly4free, travel_free,
holiday_pirates. Preise sind Paket-/Flugpreise aus Titeln — werden ehrlich
als package_est_7n (÷7 Nächte) gekennzeichnet und separat bewertet.
"""
import re
import xml.etree.ElementTree as ET
from datetime import date, timedelta

import httpx

from .base import Offer

FEEDS = {
    "fly4free": "https://www.fly4free.com/feed/",
    "travel_free": "https://travelfree.info/feed/",
    "holiday_pirates": "https://www.holidaypirates.com/feed",
}
FX_TO_EUR = {"€": 1.0, "EUR": 1.0, "£": 1.17, "GBP": 1.17, "$": 0.92, "USD": 0.92}
PRICE_RE = re.compile(r"(€|£|\$|EUR|GBP|USD)\s?([\d][\d.,]*)")
UA = "ReiseRadar/1.0 (personal deal monitor)"


def _dest_for_title(title: str, destinations: list[dict]) -> dict | None:
    low = title.lower()
    for d in destinations:
        for alias in [d["name"].lower()] + [a.lower() for a in d.get("aliases", [])]:
            if alias in low:
                return d
    return None


class RssProvider:
    name = "rss"

    def __init__(self, transport=None):
        self._transport = transport  # callable(url) -> str, für Tests

    def _fetch(self, url: str) -> str:
        if self._transport:
            return self._transport(url)
        r = httpx.get(url, timeout=20, follow_redirects=True, headers={"User-Agent": UA})
        r.raise_for_status()
        return r.text

    def search(self, cfg: dict, windows: list[dict]) -> list[Offer]:
        destinations = cfg.get("destinations", [])
        max_items = int(cfg.get("rss_max_items_per_feed", 40))
        today = date.today()
        checkin = (today + timedelta(days=14)).isoformat()
        checkout = (today + timedelta(days=21)).isoformat()
        offers: list[Offer] = []
        for feed_id, url in FEEDS.items():
            try:
                xml = self._fetch(url)
                root = ET.fromstring(xml)
            except Exception:
                continue
            items = root.iter("item")
            for idx, item in enumerate(items):
                if idx >= max_items:
                    break
                title = (item.findtext("title") or "").strip()
                link = (item.findtext("link") or "").strip()
                dest = _dest_for_title(title, destinations)
                if not dest:
                    continue
                m = PRICE_RE.search(title)
                if not m:
                    continue
                amount_raw = m.group(2).replace(".", "").replace(",", ".") if "," in m.group(2) else m.group(2).replace(".", "")
                try:
                    amount = float(amount_raw)
                except ValueError:
                    continue
                eur = round(amount * FX_TO_EUR.get(m.group(1), 1.0), 2)
                offers.append(Offer(
                    source=f"rss:{feed_id}",
                    destination=dest["name"],
                    hotel=title[:120],
                    nightly_price=round(eur / 7.0, 2),
                    total_price=eur,
                    currency="EUR",
                    url=link,
                    checkin=checkin, checkout=checkout,
                    price_basis="package_est_7n",
                ))
        return offers
