"""ReiseRadar-Tests: API, Scoring, Provider-Parser, Auth, Config.”"""
import os

from app.providers.base import extract_number
from app.providers.dataforseo import parse_items as parse_dfs
from app.providers.rss import RssProvider
from app.providers.serpapi import parse_payload as parse_serp
from app.scoring import median_price, score_offer

W = {"checkin": "2027-01-15", "checkout": "2027-01-18"}
CFG = {"stay_nights": 3, "currency": "EUR"}


# ---------- Scoring ----------
def test_median():
    assert median_price([100, 80, 90]) == 90
    assert median_price([]) is None


def test_score_offer_discount_and_rating():
    discount, score = score_offer(60, 100, 9.0, True)
    assert discount == 40.0
    assert score > 55  # 40/90*70=31.1 + 18 + 10
    d2, s2 = score_offer(120, 100, 5.0, False)
    assert d2 == -20.0 and s2 == 10.0


def test_extract_number_formats():
    assert extract_number("€1.299") == 1299
    assert extract_number("89,50 €") == 89.5
    assert extract_number({"extracted_lowest": 77}) == 77
    assert extract_number(None) is None


# ---------- Provider-Parser ----------
def test_dataforseo_parser():
    payload = {"tasks": [{"result": [{"items": [
        {"title": "Hotel Prag Eins", "price": {"lower_price": 69},
         "rating": {"value": 9.1}, "stars": 4, "amenities": ["free_cancellation"]},
        {"title": "Ohne Preis", "rating": {"value": 8.0}},
    ]}]}]}
    offers = parse_dfs(payload, "Prag", W, CFG, "dataforseo")
    assert len(offers) == 1
    assert offers[0].nightly_price == 69 and offers[0].rating == 9.1
    assert offers[0].free_cancellation is True


def test_serpapi_parser():
    payload = {
        "properties": [{"name": "Wien Hotel", "rate_per_night": {"extracted_lowest": 88},
                        "overall_rating": 8.7, "hotel_class": 4}],
        "ads": [],
    }
    offers = parse_serp(payload, "Wien", W, CFG)
    assert len(offers) == 1
    assert offers[0].nightly_price == 88 and offers[0].stars == 4


def test_rss_provider_parses_title_price_and_destination():
    xml = """<?xml version="1.0"?><rss><channel>
      <item><title>Cheap flights to Prague from €199 deal</title><link>https://example.test/a</link></item>
      <item><title>Something without price or known destination</title><link>https://example.test/b</link></item>
    </channel></rss>"""
    cfg = {**CFG, "destinations": [{"name": "Prag", "aliases": ["prague"]}]}
    empty = "<rss><channel></channel></rss>"
    p = RssProvider(transport=lambda url: xml if "fly4free" in url else empty)
    offers = p.search(cfg, [])
    assert len(offers) == 1
    assert offers[0].destination == "Prag"
    assert offers[0].total_price == 199
    assert offers[0].price_basis == "package_est_7n"


# ---------- API ----------
def test_health_and_status_masking(client):
    h = client.get("/api/health")
    assert h.status_code == 200
    body = h.json()
    assert body["status"] == "ok" and body["providers"]["demo"] is True
    assert "serpapi_key" not in str(body)  # keine Secrets im Klartext
    c = client.get("/api/config").json()
    assert set(c["secrets_configured"]) >= {"serpapi", "telegram"}


def test_scan_and_top_deals(client):
    r = client.post("/api/scan")
    assert r.status_code == 200
    j = r.json()
    assert j["status"] == "done" and j["offers"] > 0
    assert j["by_source"].get("demo", 0) > 0
    top = client.get("/api/deals/top?limit=5").json()["deals"]
    assert top
    scores = [d["score"] for d in top]
    assert scores == sorted(scores, reverse=True)
    assert all(d["nightly_price"] > 0 for d in top)


def test_second_scan_uses_history_baseline(client):
    client.post("/api/scan")
    client.post("/api/scan")
    deals = client.get("/api/deals?limit=30").json()["deals"]
    # Nach dem 1. Scan muss die Historie als Baseline dienen (samples >= 1)
    assert any(d["baseline_samples"] >= 1 for d in deals)


def test_config_put_and_validation(client):
    bad = client.put("/api/config", json={"destinations": []})
    assert bad.status_code == 400
    ok = client.put("/api/config", json={"stay_nights": 4})
    assert ok.status_code == 200
    assert client.get("/api/config").json()["config"]["stay_nights"] == 4
    client.put("/api/config", json={"stay_nights": 3})  # zurücksetzen


def test_api_token_guard(client, monkeypatch):
    monkeypatch.setenv("REISERADAR_API_TOKEN", "test-secret")
    assert client.post("/api/scan").status_code == 401
    assert client.post("/api/scan", headers={"X-Api-Token": "test-secret"}).status_code == 200
    monkeypatch.delenv("REISERADAR_API_TOKEN")
