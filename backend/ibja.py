"""Gold and silver reference rates from IBJA (India Bullion and Jewellers Association).

ibjarates.com publishes the day's benchmark rates in plain HTML, so a normal
HTTP request is enough. No Selenium, no jeweller site layouts to keep up with.
IBJA rates exclude GST and making charges.

Page values: gold per 10 g by purity (999/916/750/585), silver per kg.
"""

from __future__ import annotations

import logging
import re

import httpx

logger = logging.getLogger(__name__)

URL = "https://ibjarates.com/"
PURITY_TO_KARAT = {"999": "24KT", "916": "22KT", "750": "18KT", "585": "14KT"}


def parse(html: str) -> dict[str, int]:
    """Return per-gram prices keyed like the metal_rates table (24KT … Silver)."""
    def value(label: str) -> int | None:
        # Prefer the afternoon (PM) fix, fall back to the morning (AM) one.
        for session in ("PM", "AM"):
            m = re.search(rf'id="{label}_{session}"[^>]*>\s*([\d,]+)\s*<', html)
            if m:
                number = int(m.group(1).replace(",", ""))
                if number > 0:
                    return number
        return None

    rates: dict[str, int] = {}
    for purity, karat in PURITY_TO_KARAT.items():
        per_10g = value(f"lblGold{purity}")
        if per_10g:
            rates[karat] = round(per_10g / 10)
    silver_per_kg = value("lblSilver999")
    if silver_per_kg:
        rates["Silver"] = round(silver_per_kg / 1000)
    return rates


def fetch(timeout: float = 10.0) -> dict[str, int]:
    """Download and parse today's IBJA rates. Raises on failure or empty data."""
    response = httpx.get(URL, timeout=timeout, headers={"User-Agent": "Mozilla/5.0 (Finace rates)"}, follow_redirects=True)
    response.raise_for_status()
    rates = parse(response.text)
    if "22KT" not in rates and "24KT" not in rates:
        raise ValueError("IBJA page did not contain gold rates.")
    return rates


def save(rates: dict[str, int], execute) -> None:
    """Upsert today's rates through ``execute(sql, params)``."""
    from datetime import date

    today = date.today()
    for karat, price in rates.items():
        execute(
            "INSERT INTO metal_rates (date, metal, karat, price) VALUES (%s,%s,%s,%s) "
            "ON DUPLICATE KEY UPDATE price=VALUES(price)",
            (today, "Silver" if karat == "Silver" else "Gold", karat, int(price)),
        )
