"""Demo-Provider: deterministische Beispielangebote (REISERADAR_DEMO_MODE=1).

Erzeugt pro Fenster 3 Angebote um den Basispreis des Ziels; jeder ~4. Treffer
ist ein eingebauter Preis-Ausreißer (-30…-45 %), damit Scoring/Digest sofort
ohne Keys sichtbar funktionieren. In Produktion abschalten.
"""
import hashlib

from .base import Offer

HOTEL_SUFFIXES = ["Grand Hotel", "Residenz", "Altstadt Hotel", "Seehof", "Boutique Hotel", "Parkhotel"]


def _rng(seed: str) -> int:
    return int(hashlib.sha256(seed.encode()).hexdigest()[:8], 16)


class DemoProvider:
    name = "demo"

    def search(self, cfg: dict, windows: list[dict]) -> list[Offer]:
        offers: list[Offer] = []
        for w in windows:
            dest = w["destination"]
            base = float(dest.get("base_nightly_eur") or 100)
            for i in range(3):
                r = _rng(f"{dest['name']}|{w['checkin']}|{i}")
                factor = 0.9 + ((r >> 3) % 40) / 100.0        # 0,90 … 1,29
                if i == 0 and (r % 4 == 0):
                    factor = 0.55 + ((r >> 5) % 15) / 100.0   # Ausreißer 0,55 … 0,69
                price = round(base * factor, 2)
                offers.append(Offer(
                    source="demo",
                    destination=dest["name"],
                    hotel=f"Hotel {dest['name']} {HOTEL_SUFFIXES[r % len(HOTEL_SUFFIXES)]}",
                    nightly_price=price,
                    total_price=round(price * int(cfg.get("stay_nights", 3)), 2),
                    currency=cfg.get("currency", "EUR"),
                    rating=round(7.8 + ((r >> 7) % 18) / 10.0, 1),
                    stars=float(3 + (r % 3)),
                    free_cancellation=(r % 3 == 0),
                    checkin=w["checkin"], checkout=w["checkout"],
                    price_basis="per_night",
                ))
        return offers
