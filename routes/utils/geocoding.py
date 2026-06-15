import json
import math
import time
from pathlib import Path

import requests
from django.conf import settings

_cache: dict | None = None
_cache_dirty = False


def haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance between two points in miles."""
    r = 3958.8
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _get_cache() -> dict:
    global _cache
    if _cache is None:
        path = settings.GEOCODE_CACHE_PATH
        if path.exists():
            with open(path, encoding="utf-8") as f:
                _cache = json.load(f)
        else:
            _cache = {}
    return _cache


def flush_geocode_cache() -> None:
    """Persist in-memory geocode cache to disk."""
    global _cache_dirty
    if not _cache_dirty:
        return
    path = settings.GEOCODE_CACHE_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(_get_cache(), f)
    _cache_dirty = False


def geocode_location(name: str, state: str | None = None) -> tuple[float, float]:
    """
    Resolve a US place name to coordinates using Open-Meteo (free, no API key).
    Results are cached in memory and on disk.
    """
    global _cache_dirty
    cache_key = f"{name.strip().lower()}|{(state or '').strip().lower()}"
    cache = _get_cache()

    if cache_key in cache:
        entry = cache[cache_key]
        return entry["lat"], entry["lng"]

    response = requests.get(
        settings.GEOCODING_API_URL,
        params={"name": name.strip(), "count": 10, "language": "en", "format": "json"},
        timeout=15,
    )
    response.raise_for_status()
    results = response.json().get("results") or []

    state_full = _state_name(state).lower() if state else None

    for result in results:
        if result.get("country_code") != "US":
            continue
        if state_full and result.get("admin1", "").lower() != state_full:
            continue
        lat, lng = result["latitude"], result["longitude"]
        cache[cache_key] = {"lat": lat, "lng": lng}
        _cache_dirty = True
        return lat, lng

    if not state:
        for result in results:
            if result.get("country_code") == "US":
                lat, lng = result["latitude"], result["longitude"]
                cache[cache_key] = {"lat": lat, "lng": lng}
                _cache_dirty = True
                return lat, lng

    raise ValueError(f"Could not geocode location: {name}, {state}")


def geocode_city_state(city: str, state: str) -> tuple[float, float] | None:
    """Geocode a city/state pair; returns None when lookup fails."""
    try:
        return geocode_location(city, state)
    except (ValueError, requests.RequestException):
        return None


def _state_name(abbr: str) -> str:
    """Map state abbreviation to full name for geocoder matching."""
    states = {
        "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas",
        "CA": "California", "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware",
        "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho",
        "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
        "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland",
        "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi",
        "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
        "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
        "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma",
        "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina",
        "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah",
        "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia",
        "WI": "Wisconsin", "WY": "Wyoming", "DC": "District of Columbia",
    }
    return states.get(abbr.upper(), abbr)
