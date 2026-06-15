from django.conf import settings


def optimize_fuel_stops(
    route_distance_miles: float,
    stations: list[dict],
    max_range_miles: float | None = None,
    mpg: float | None = None,
) -> tuple[list[dict], float]:
    """
    Find minimum-cost fuel stops using dynamic programming.

    Assumes the vehicle starts with a full tank (500-mile range at 10 MPG).
    At each stop, only the fuel consumed since the previous stop is repurchased.
    """
    max_range = max_range_miles or settings.MAX_RANGE_MILES
    mpg = mpg or settings.MPG
    inf = float("inf")

    sorted_stations = sorted(stations, key=lambda s: s["distance_miles"])
    points = [{"distance_miles": 0.0, "is_end": False}] + sorted_stations
    points.append({"distance_miles": route_distance_miles, "is_end": True})

    n = len(points)
    dp = [inf] * n
    parent = [-1] * n
    dp[0] = 0.0

    for i in range(1, n):
        for j in range(i):
            dist = points[i]["distance_miles"] - points[j]["distance_miles"]
            if dist > max_range or dp[j] == inf:
                continue

            if points[i].get("is_end"):
                cost = dp[j]
            else:
                cost = dp[j] + (dist / mpg) * points[i]["retail_price"]

            if cost < dp[i]:
                dp[i] = cost
                parent[i] = j

    if dp[-1] == inf:
        raise ValueError(
            "Cannot complete this route with the available fuel stations and vehicle range."
        )

    # Reconstruct fuel stops (exclude start and end)
    stop_indices = []
    idx = n - 1
    while parent[idx] != -1:
        if not points[idx].get("is_end") and idx != 0:
            stop_indices.append(idx)
        idx = parent[idx]
    stop_indices.reverse()

    selected = []
    total_cost = 0.0
    prev_mile = 0.0

    for i in stop_indices:
        station = points[i]
        dist = station["distance_miles"] - prev_mile
        gallons = dist / mpg
        stop_cost = gallons * station["retail_price"]
        total_cost += stop_cost
        selected.append({
            **station,
            "gallons_purchased": round(gallons, 2),
            "fuel_cost": round(stop_cost, 2),
        })
        prev_mile = station["distance_miles"]

    return selected, round(total_cost, 2)
