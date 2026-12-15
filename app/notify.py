"""Optionaler Telegram-Digest (nur bei echten Ausreißern)."""
import httpx

from .config import secrets


def format_digest(deals: list[dict]) -> str:
    lines = ["☀️ *ReiseRadar – Top-Angebote*", ""]
    for i, d in enumerate(deals, 1):
        disc = f" (−{d['discount_pct']:.0f} % vs. Median)" if d.get("discount_pct") else ""
        hotel = d["hotel"].replace("*", "").replace("_", " ")
        lines.append(
            f"{i}. *{d['destination']}* · {hotel}\n"
            f"   {d['nightly_price']:.0f} €/Nacht{disc} · Bewertung {d.get('rating') or '–'}"
            f"{' · frei stornierbar' if d.get('free_cancellation') else ''}\n"
            f"   📅 {d.get('checkin')} → {d.get('checkout')}"
        )
        if d.get("url"):
            lines.append(f"   [Ansehen]({d['url']})")
    return "\n".join(lines)


def send_telegram(text: str) -> bool:
    s = secrets()
    token, chat = s["telegram_bot_token"], s["telegram_chat_id"]
    if not token or not chat:
        return False
    try:
        r = httpx.post(f"https://api.telegram.org/bot{token}/sendMessage",
                       json={"chat_id": chat, "text": text, "parse_mode": "Markdown",
                             "disable_web_page_preview": True}, timeout=20)
        return r.status_code == 200
    except Exception:
        return False
