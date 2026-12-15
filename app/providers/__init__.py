"""Provider-Registry: auto aus Env/Secrets, per REISERADAR_PROVIDERS überschreibbar."""
import os

from ..config import provider_status, secrets
from .dataforseo import DataForSeoProvider
from .demo import DemoProvider
from .rss import RssProvider
from .serpapi import SerpApiProvider


def build_providers() -> list:
    status = provider_status()
    wanted = os.environ.get("REISERADAR_PROVIDERS", "").strip()
    if wanted:
        names = {n.strip() for n in wanted.split(",") if n.strip()}
    else:
        names = {"rss"}
        if status["demo"]:
            names.add("demo")
        if status["dataforseo_direct"] or status["dataforseo_via_treg"]:
            names.add("dataforseo")
        if status["serpapi"]:
            names.add("serpapi")
    providers = []
    if "demo" in names:
        providers.append(DemoProvider())
    if "rss" in names:
        providers.append(RssProvider())
    if "dataforseo" in names:
        providers.append(DataForSeoProvider())
    if "serpapi" in names:
        providers.append(SerpApiProvider())
    return providers


def configured_api_providers() -> set[str]:
    s = secrets()
    out = set()
    if s["dataforseo_login"] or s["treg_token"]:
        out.add("dataforseo")
    if s["serpapi_key"]:
        out.add("serpapi")
    return out
