"""Einheitliches Angebots-Modell aller Provider."""
import hashlib
from dataclasses import asdict, dataclass, field


@dataclass
class Offer:
    source: str
    destination: str
    hotel: str
    nightly_price: float
    url: str = ""
    total_price: float | None = None
    currency: str = "EUR"
    rating: float | None = None
    stars: float | None = None
    free_cancellation: bool = False
    checkin: str = ""
    checkout: str = ""
    price_basis: str = "per_night"  # per_night | package_est_7n
    raw: dict = field(default_factory=dict)

    @property
    def offer_key(self) -> str:
        h = hashlib.sha1(f"{self.source}|{self.hotel.lower()}|{self.checkin}|{self.destination}".encode())
        return h.hexdigest()

    def to_dict(self) -> dict:
        d = asdict(self)
        d["offer_key"] = self.offer_key
        d.pop("raw", None)
        return d


class ProviderError(Exception):
    pass


def extract_number(value) -> float | None:
    """Zahlen aus defensiven Provider-Payloads ziehen (€1.299, 89.5, {'extracted_lowest': 89} …)."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, dict):
        for k in ("extracted_lowest", "extracted", "lowest", "value", "amount", "price"):
            if k in value:
                n = extract_number(value[k])
                if n is not None:
                    return n
        return None
    if isinstance(value, str):
        import re
        m = re.search(r"[\d][\d.,]*", value.replace(" ", ""))
        if not m:
            return None
        s = m.group(0)
        # deutsches Tausenderformat ohne Dezimalkomma: 1.299 -> 1299
        if re.fullmatch(r"\d{1,3}(\.\d{3})+", s):
            s = s.replace(".", "")
        # deutsches Format 1.299,50 -> 1299.50 ; englisch 1,299.50 -> 1299.50
        if "," in s and "." in s:
            s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
        elif "," in s and s.rfind(",") == len(s) - 3:
            s = s.replace(",", ".")
        else:
            s = s.replace(",", "")
        try:
            return float(s)
        except ValueError:
            return None
    return None
