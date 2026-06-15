import requests
from django.conf import settings


def get_route(start_lng: float, start_lat: float, end_lng: float, end_lat: float) -> dict:
    """
    Fetch a driving route from OSRM (free, no API key).
    Returns distance in miles, duration in hours, and GeoJSON coordinates [lng, lat].
    """
    coords = f"{start_lng},{start_lat};{end_lng},{end_lat}"
    response = requests.get(
        f"{settings.OSRM_BASE_URL.rstrip('/')}/route/v1/driving/{coords}",
        params={"overview": "full", "geometries": "geojson", "steps": "false"},
        timeout=30,
    )
    response.raise_for_status()
    data = response.json()

    if data.get("code") != "Ok" or not data.get("routes"):
        raise ValueError(f"Routing failed: {data.get('message', 'unknown error')}")

    route = data["routes"][0]
    return {
        "distance_miles": route["distance"] / 1609.34,
        "duration_hours": route["duration"] / 3600,
        "geometry": route["geometry"]["coordinates"],
    }
