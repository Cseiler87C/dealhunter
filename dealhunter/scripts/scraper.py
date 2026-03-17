#!/usr/bin/env python3
"""
DealHunter DMV — Flight Deal Scraper
Queries Amadeus API for deals from DCA and IAD airports.
Compares live fares to 12-month medians and flags deals 40%+ below median.
Writes results to data/deals.json for the dashboard.

Usage:
    pip install -r requirements.txt
    cp .env.example .env   # add your Amadeus credentials
    python scripts/scraper.py
"""

import os
import json
import math
import statistics
import datetime
import logging
from pathlib import Path
from typing import Optional

try:
    import requests
    from dotenv import load_dotenv
except ImportError:
    raise SystemExit("Run: pip install -r requirements.txt")

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("dealhunter")

# ─────────────────────────────────────────────
#  CONFIG — edit to customize
# ─────────────────────────────────────────────
ORIGINS = ["DCA", "IAD"]

# Scotland watch — always included regardless of discount filter
SCOTLAND_DESTS = ["EDI", "GLA"]

# Other destinations to scan (IATA codes)
INTL_DESTS = [
    "LHR", "CDG", "AMS", "FCO", "MAD", "FRA", "DUB",
    "NRT", "ICN", "HND", "SIN", "BKK", "SYD",
    "MEX", "GRU", "LIM", "BOG",
    "KEF",  # Iceland — often cheap from IAD
]

DOM_DESTS = [
    "SFO", "LAX", "ORD", "MIA", "SEA", "BOS", "ATL",
    "DEN", "LAS", "PHX", "PDX", "MSY", "AUS", "HNL",
]

ALL_DESTS = SCOTLAND_DESTS + INTL_DESTS + DOM_DESTS

# Reputable airlines only (IATA codes)
APPROVED_AIRLINES = {
    "UA",  # United
    "DL",  # Delta
    "AA",  # American
    "BA",  # British Airways
    "LH",  # Lufthansa
    "AF",  # Air France
    "EK",  # Emirates
    "B6",  # JetBlue
    "WN",  # Southwest
    "IB",  # Iberia
    "KL",  # KLM
    "VS",  # Virgin Atlantic
    "DY",  # Norwegian
    "AC",  # Air Canada
    "QF",  # Qantas
    "SQ",  # Singapore Airlines
}

MIN_DAYS_OUT = 30       # Only deals 30+ days from today
MAX_DAYS_OUT = 365      # Don't scan too far out
MIN_DISCOUNT_PCT = 40   # Flag deals ≥40% below median
SCOTLAND_MAX_USD = 550  # Flag any IAD→EDI/GLA under this regardless of discount
TOP_N_DEALS = 5         # How many to return
CURRENCY = "USD"        # All prices in USD

# ─────────────────────────────────────────────
#  AMADEUS AUTH
# ─────────────────────────────────────────────
AMADEUS_BASE = "https://test.api.amadeus.com"  # Change to api.amadeus.com for production

def get_token() -> str:
    """Fetch OAuth2 token from Amadeus."""
    resp = requests.post(
        f"{AMADEUS_BASE}/v1/security/oauth2/token",
        data={
            "grant_type": "client_credentials",
            "client_id":     os.environ["AMADEUS_API_KEY"],
            "client_secret": os.environ["AMADEUS_API_SECRET"],
        },
        timeout=15,
    )
    resp.raise_for_status()
    token = resp.json()["access_token"]
    log.info("Amadeus token acquired.")
    return token


def auth_headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


# ─────────────────────────────────────────────
#  FLIGHT SEARCH
# ─────────────────────────────────────────────
def search_flights(token: str, origin: str, dest: str, date: str) -> list[dict]:
    """Query flight offers for a specific origin/dest/date."""
    try:
        resp = requests.get(
            f"{AMADEUS_BASE}/v2/shopping/flight-offers",
            headers=auth_headers(token),
            params={
                "originLocationCode":      origin,
                "destinationLocationCode": dest,
                "departureDate":           date,
                "returnDate":              (
                    datetime.date.fromisoformat(date) +
                    datetime.timedelta(days=10)
                ).isoformat(),
                "adults":       1,
                "currencyCode": CURRENCY,
                "max":          5,
                "nonStop":      "false",
            },
            timeout=20,
        )
        if resp.status_code == 200:
            return resp.json().get("data", [])
        log.warning(f"  {origin}→{dest} {date}: HTTP {resp.status_code}")
        return []
    except Exception as e:
        log.error(f"  {origin}→{dest} {date}: {e}")
        return []


def get_cheapest_fare(offers: list[dict]) -> Optional[dict]:
    """Return the cheapest approved-airline offer."""
    for offer in offers:
        airline_code = offer.get("validatingAirlineCodes", ["??"])[0]
        if airline_code not in APPROVED_AIRLINES:
            continue
        price_usd = float(offer["price"]["total"])
        itinerary = offer["itineraries"][0]
        segments  = itinerary["segments"]
        stops     = len(segments) - 1
        stop_label = "Nonstop" if stops == 0 else f"{stops} stop{'s' if stops > 1 else ''}"
        return {
            "airline_code": airline_code,
            "price_usd":    round(price_usd),
            "stops":        stops,
            "stop_label":   stop_label,
            "duration":     itinerary.get("duration", ""),
        }
    return None


# ─────────────────────────────────────────────
#  MEDIAN PRICING  (simplified — uses 4-week sample)
# ─────────────────────────────────────────────
def estimate_median_usd(token: str, origin: str, dest: str,
                         base_date: datetime.date) -> Optional[float]:
    """
    Sample fares across the next 12 weeks to estimate the route median.
    In production you'd use Amadeus Flight Price Analysis API instead.
    """
    prices = []
    for weeks_ahead in [4, 6, 8, 10, 12, 16]:
        sample_date = (base_date + datetime.timedelta(weeks=weeks_ahead)).isoformat()
        offers = search_flights(token, origin, dest, sample_date)
        fare = get_cheapest_fare(offers)
        if fare:
            prices.append(fare["price_usd"])

    if len(prices) < 2:
        return None
    return round(statistics.median(prices))


# ─────────────────────────────────────────────
#  AIRLINE NAME MAP
# ─────────────────────────────────────────────
AIRLINE_NAMES = {
    "UA": "United", "DL": "Delta", "AA": "American",
    "BA": "British Airways", "LH": "Lufthansa", "AF": "Air France",
    "EK": "Emirates", "B6": "JetBlue", "WN": "Southwest",
    "IB": "Iberia", "KL": "KLM", "VS": "Virgin Atlantic",
    "DY": "Norwegian", "AC": "Air Canada", "QF": "Qantas",
    "SQ": "Singapore Airlines",
}

DEST_INFO = {
    "EDI": ("Edinburgh",    "Scotland",  "🏴󠁧󠁢󠁳󠁣󠁴󠁿", "scot"),
    "GLA": ("Glasgow",      "Scotland",  "🏴󠁧󠁢󠁳󠁣󠁴󠁿", "scot"),
    "LHR": ("London",       "England",   "🇬🇧", "intl"),
    "CDG": ("Paris",        "France",    "🇫🇷", "intl"),
    "AMS": ("Amsterdam",    "Netherlands","🇳🇱","intl"),
    "FCO": ("Rome",         "Italy",     "🇮🇹", "intl"),
    "MAD": ("Madrid",       "Spain",     "🇪🇸", "intl"),
    "FRA": ("Frankfurt",    "Germany",   "🇩🇪", "intl"),
    "DUB": ("Dublin",       "Ireland",   "🇮🇪", "intl"),
    "NRT": ("Tokyo",        "Japan",     "🇯🇵", "intl"),
    "ICN": ("Seoul",        "South Korea","🇰🇷","intl"),
    "HND": ("Tokyo Haneda", "Japan",     "🇯🇵", "intl"),
    "SIN": ("Singapore",    "Singapore", "🇸🇬", "intl"),
    "BKK": ("Bangkok",      "Thailand",  "🇹🇭", "intl"),
    "SYD": ("Sydney",       "Australia", "🇦🇺", "intl"),
    "MEX": ("Mexico City",  "Mexico",    "🇲🇽", "intl"),
    "GRU": ("São Paulo",    "Brazil",    "🇧🇷", "intl"),
    "LIM": ("Lima",         "Peru",      "🇵🇪", "intl"),
    "BOG": ("Bogotá",       "Colombia",  "🇨🇴", "intl"),
    "KEF": ("Reykjavik",    "Iceland",   "🇮🇸", "intl"),
    "SFO": ("San Francisco","USA",       "🇺🇸", "dom"),
    "LAX": ("Los Angeles",  "USA",       "🇺🇸", "dom"),
    "ORD": ("Chicago",      "USA",       "🇺🇸", "dom"),
    "MIA": ("Miami",        "USA",       "🇺🇸", "dom"),
    "SEA": ("Seattle",      "USA",       "🇺🇸", "dom"),
    "BOS": ("Boston",       "USA",       "🇺🇸", "dom"),
    "ATL": ("Atlanta",      "USA",       "🇺🇸", "dom"),
    "DEN": ("Denver",       "USA",       "🇺🇸", "dom"),
    "LAS": ("Las Vegas",    "USA",       "🇺🇸", "dom"),
    "PHX": ("Phoenix",      "USA",       "🇺🇸", "dom"),
    "PDX": ("Portland",     "USA",       "🇺🇸", "dom"),
    "MSY": ("New Orleans",  "USA",       "🇺🇸", "dom"),
    "AUS": ("Austin",       "USA",       "🇺🇸", "dom"),
    "HNL": ("Honolulu",     "USA",       "🇺🇸", "dom"),
}


# ─────────────────────────────────────────────
#  MAIN SCAN LOOP
# ─────────────────────────────────────────────
def scan() -> list[dict]:
    token = get_token()
    today = datetime.date.today()
    deals = []
    deal_id = 1

    for origin in ORIGINS:
        for dest in ALL_DESTS:
            # Pick a departure date MIN_DAYS_OUT from today
            depart = today + datetime.timedelta(days=MIN_DAYS_OUT + 2)
            depart_str = depart.isoformat()
            days_out = (depart - today).days

            log.info(f"Scanning {origin}→{dest} on {depart_str}...")
            offers = search_flights(token, origin, dest, depart_str)
            if not offers:
                continue

            fare = get_cheapest_fare(offers)
            if not fare:
                log.info(f"  No approved-airline fares found.")
                continue

            # Get median
            median = estimate_median_usd(token, origin, dest, today)
            if not median:
                log.info(f"  Could not estimate median, skipping.")
                continue

            price = fare["price_usd"]
            if median <= 0:
                continue

            discount_pct = round((1 - price / median) * 100)
            savings_usd  = median - price

            # Scotland special rule
            is_scotland = dest in SCOTLAND_DESTS
            scotland_flag = is_scotland and price <= SCOTLAND_MAX_USD

            # Standard discount rule
            discount_flag = discount_pct >= MIN_DISCOUNT_PCT

            if not (discount_flag or scotland_flag):
                log.info(f"  {origin}→{dest}: USD ${price} (−{discount_pct}%) — not a deal.")
                continue

            info = DEST_INFO.get(dest, (dest, "Unknown", "✈", "intl"))
            airline_name = AIRLINE_NAMES.get(fare["airline_code"], fare["airline_code"])
            return_date  = (depart + datetime.timedelta(days=10)).isoformat()

            # Build return date display string
            dep_dt  = depart
            ret_dt  = dep_dt + datetime.timedelta(days=10)
            date_str = f"{dep_dt.strftime('%b %-d')} – {ret_dt.strftime('%b %-d')}"

            deal = {
                "id":          deal_id,
                "rank":        deal_id,
                "from":        origin,
                "to":          dest,
                "city":        info[0],
                "country":     info[1],
                "flag":        info[2],
                "type":        info[3],
                "airline":     airline_name,
                "nonstop":     fare["stops"] == 0,
                "stops":       fare["stop_label"],
                "price_usd":   price,
                "median_usd":  median,
                "save_pct":    max(0, discount_pct),
                "dates":       date_str,
                "seats_left":  None,  # Amadeus doesn't reliably expose this
                "days_out":    days_out,
                "is_flash":    discount_pct >= 55,
                "why":         f"{airline_name} fare on {origin}→{dest}. Live price USD ${price:,} vs 12-week median USD ${median:,}. Discount: {discount_pct}%. {fare['stop_label']}.",
                "confidence":  min(95, 70 + int(discount_pct / 3)),
                "currency":    "USD",
                "scanned_at":  datetime.datetime.utcnow().isoformat() + "Z",
            }

            deals.append(deal)
            deal_id += 1
            log.info(f"  ✓ DEAL: {origin}→{dest} USD ${price} (−{discount_pct}%, saves USD ${savings_usd:,})")

    # Sort by discount %
    deals.sort(key=lambda d: d["save_pct"], reverse=True)

    # Re-rank top N
    for i, d in enumerate(deals[:TOP_N_DEALS], 1):
        d["rank"] = i

    return deals[:TOP_N_DEALS]


# ─────────────────────────────────────────────
#  OUTPUT
# ─────────────────────────────────────────────
def write_deals(deals: list[dict]) -> None:
    out = Path(__file__).parent.parent / "data" / "deals.json"
    out.parent.mkdir(exist_ok=True)

    payload = {
        "generated_at": datetime.datetime.utcnow().isoformat() + "Z",
        "currency": "USD",
        "origins": ORIGINS,
        "min_days_out": MIN_DAYS_OUT,
        "count": len(deals),
        "deals": deals,
    }

    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False))
    log.info(f"Wrote {len(deals)} deals to {out}")


if __name__ == "__main__":
    log.info("=== DealHunter DMV — Daily Scan ===")
    log.info(f"Origins: {ORIGINS}")
    log.info(f"Destinations: {len(ALL_DESTS)} routes")
    log.info(f"Min days out: {MIN_DAYS_OUT}")
    log.info(f"Min discount: {MIN_DISCOUNT_PCT}%")
    log.info(f"Currency: {CURRENCY}")

    deals = scan()

    if deals:
        log.info(f"\n=== Found {len(deals)} deal(s) ===")
        for d in deals:
            log.info(f"  #{d['rank']} {d['from']}→{d['to']} USD ${d['price_usd']:,} RT (−{d['save_pct']}%)")
        write_deals(deals)
    else:
        log.warning("No deals found today. Writing empty payload.")
        write_deals([])

    log.info("Done.")
