"""Reine Scoring-Funktionen (ohne IO, voll testbar).

Score 0-100: Preisnachlass ggü. Baseline (bis 70) + Gästebewertung (bis 20)
+ kostenlose Stornierung (10). Baseline = Median historischer Nachtpreise
des Ziels; ohne Historie dient config.base_nightly_eur als Näherung.
"""
import statistics
from typing import Optional, Sequence


def median_price(prices: Sequence[float]) -> Optional[float]:
    vals = [float(p) for p in prices if p and float(p) > 0]
    if not vals:
        return None
    return round(statistics.median(vals), 2)


def score_offer(price: float, baseline: Optional[float], rating: Optional[float],
                free_cancellation: bool) -> tuple[Optional[float], float]:
    discount = None
    score = 0.0
    if baseline and price > 0:
        discount = max(-50.0, min(90.0, (baseline - price) / baseline * 100.0))
        if discount > 0:
            score += discount / 90.0 * 70.0
    if rating:
        score += max(0.0, min(10.0, float(rating))) / 10.0 * 20.0
    if free_cancellation:
        score += 10.0
    return (round(discount, 1) if discount is not None else None, round(min(100.0, score), 1))
