import math

from .geocoding import haversine_miles


def sample_coordinates(coordinates: list[list[float]], every_nth: int = 1) -> list[list[float]]:
    """Return every nth coordinate, always including the first and last point."""
    if every_nth <= 1 or len(coordinates) <= 2:
        return coordinates

    sampled = [coordinates[i] for i in range(0, len(coordinates), every_nth)]
    if sampled[-1] != coordinates[-1]:
        sampled.append(coordinates[-1])
    return sampled


def build_route_index(coordinates: list[list[float]], sample_every: int = 50) -> list[dict]:
    """
    Build a sampled index of route points with cumulative distance in miles.
    OSRM returns dense coordinates; sampling keeps lookups fast.
    """
    if not coordinates:
        return []

    points = [{"lng": coordinates[0][0], "lat": coordinates[0][1], "distance_miles": 0.0}]
    total = 0.0

    for i in range(1, len(coordinates)):
        lng, lat = coordinates[i]
        prev = coordinates[i - 1]
        total += haversine_miles(prev[1], prev[0], lat, lng)
        if i % sample_every == 0 or i == len(coordinates) - 1:
            points.append({"lng": lng, "lat": lat, "distance_miles": total})

    return points


def station_along_route(
    station_lat: float,
    station_lng: float,
    route_points: list[dict],
    corridor_miles: float,
) -> float | None:
    """
    Return the distance along the route (miles from start) for a station near the route.
    Returns None if the station is outside the corridor.
    """
    best_dist = float("inf")
    best_route_mile = None

    for point in route_points:
        off_route = haversine_miles(station_lat, station_lng, point["lat"], point["lng"])
        if off_route <= corridor_miles and off_route < best_dist:
            best_dist = off_route
            best_route_mile = point["distance_miles"]

    return best_route_mile


def route_bounding_box(route_points: list[dict], padding_miles: float = 50) -> tuple[float, float, float, float]:
    """Return (min_lat, max_lat, min_lng, max_lng) with padding."""
    lats = [p["lat"] for p in route_points]
    lngs = [p["lng"] for p in route_points]
    pad_deg = padding_miles / 69.0
    return (
        min(lats) - pad_deg,
        max(lats) + pad_deg,
        min(lngs) - pad_deg,
        max(lngs) + pad_deg,
    )

def filter_stations_near_route(stations, route_points: list[dict], corridor_miles: float) -> list[dict]:
    """Attach route distance to stations within the route corridor."""
    matched = []

    for station in stations:
        route_mile = station_along_route(
            station.latitude, station.longitude, route_points, corridor_miles
        )
        if route_mile is None:
            continue
        matched.append({
            "id": station.id,
            "name": station.name,
            "address": station.address,
            "city": station.city,
            "state": station.state,
            "retail_price": station.retail_price,
            "latitude": station.latitude,
            "longitude": station.longitude,
            "distance_miles": route_mile,
        })

    # Keep cheapest price per approximate location along route (within 5 miles)
    matched.sort(key=lambda s: s["distance_miles"])
    deduped = []
    for station in matched:
        if deduped and abs(station["distance_miles"] - deduped[-1]["distance_miles"]) < 5:
            if station["retail_price"] < deduped[-1]["retail_price"]:
                deduped[-1] = station
        else:
            deduped.append(station)

    return deduped
