from django.conf import settings
from drf_spectacular.utils import OpenApiExample, OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.request import Request
from rest_framework.response import Response

from .models import FuelStation
from .serializers import ErrorSerializer, RoutePlanResponseSerializer
from .utils.fuel_optimizer import optimize_fuel_stops
from .utils.geocoding import geocode_location
from .utils.geometry import (
    build_route_index,
    filter_stations_near_route,
    route_bounding_box,
    sample_coordinates,
)
from .utils.routing import get_route


def _parse_coords(params, prefix: str) -> tuple[float, float] | None:
    lat = params.get(f"{prefix}_lat")
    lng = params.get(f"{prefix}_lng")
    if lat and lng:
        return float(lng), float(lat)
    return None


def _resolve_location(params, prefix: str) -> tuple[float, float, str]:
    coords = _parse_coords(params, prefix)
    if coords:
        label = params.get(prefix, f"{coords[1]}, {coords[0]}")
        return coords[0], coords[1], label

    location = params.get(prefix, "").strip()
    if not location:
        raise ValueError(f"Provide '{prefix}' (e.g. 'Chicago, IL') or '{prefix}_lat' and '{prefix}_lng'.")

    if "," in location:
        name, state = [part.strip() for part in location.split(",", 1)]
    else:
        name, state = location, None

    lat, lng = geocode_location(name, state)
    return lng, lat, location


def _parse_positive_int(raw, name: str) -> int:
    try:
        value = int(raw)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a positive integer.")
    if value < 1:
        raise ValueError(f"{name} must be at least 1.")
    return value


def _parse_geometry_every(params) -> int:
    raw = params.get("geometry_every", "50")
    return _parse_positive_int(raw, "geometry_every")


def _parse_route_sample_every(params) -> int:
    raw = params.get("route_sample_every")
    if raw is None:
        return settings.ROUTE_SAMPLE_EVERY
    return _parse_positive_int(raw, "route_sample_every")


@extend_schema(
    summary="Plan a route with optimal fuel stops",
    description=(
        "Returns a driving route between two US locations with cost-optimal fuel stops. "
        "Vehicle assumptions: 500-mile range, 10 MPG, starts with a full tank.\n\n"
        "Provide **start** and **end** as city names, or use coordinate pairs "
        "(start_lat + start_lng, end_lat + end_lng) instead.\n\n"
        "Use **geometry_every** to downsample route coordinates in the response "
        "(default 50). Set to 1 for the full OSRM geometry.\n\n"
        "Use **route_sample_every** to control internal route sampling for fuel-station "
        "matching (default from ROUTE_SAMPLE_EVERY env, 50). Higher = faster, coarser matching. "
        "On Chicago→LA, sample@50 gives the same 11 stops as sample@20 with <$1 cost difference.\n\n"
        "**Example routes:** Chicago → Denver (~1,000 mi, fast demo) | Chicago → Los Angeles (~2,000 mi, more fuel stops)"
    ),
    parameters=[
        OpenApiParameter(
            name="start",
            type=str,
            location=OpenApiParameter.QUERY,
            description='Start city and state. Required unless start_lat and start_lng are provided.',
            required=True,
            default="Chicago, IL",
            examples=[OpenApiExample("Chicago", value="Chicago, IL")],
        ),
        OpenApiParameter(
            name="start_lat",
            type=float,
            location=OpenApiParameter.QUERY,
            description="Start latitude. Use with start_lng instead of start.",
            required=False,
            default=41.8781,
            examples=[OpenApiExample("Chicago", value=41.8781)],
        ),
        OpenApiParameter(
            name="start_lng",
            type=float,
            location=OpenApiParameter.QUERY,
            description="Start longitude. Use with start_lat instead of start.",
            required=False,
            default=-87.6298,
            examples=[OpenApiExample("Chicago", value=-87.6298)],
        ),
        OpenApiParameter(
            name="end",
            type=str,
            location=OpenApiParameter.QUERY,
            description='End city and state. Required unless end_lat and end_lng are provided.',
            required=True,
            default="Denver, CO",
            examples=[
                OpenApiExample("Denver (~1,000 mi)", value="Denver, CO"),
                OpenApiExample("Los Angeles (~2,000 mi)", value="Los Angeles, CA"),
            ],
        ),
        OpenApiParameter(
            name="end_lat",
            type=float,
            location=OpenApiParameter.QUERY,
            description="End latitude. Use with end_lng instead of end.",
            required=False,
            default=39.7392,
            examples=[
                OpenApiExample("Denver", value=39.7392),
                OpenApiExample("Los Angeles", value=34.0522),
            ],
        ),
        OpenApiParameter(
            name="end_lng",
            type=float,
            location=OpenApiParameter.QUERY,
            description="End longitude. Use with end_lat instead of end.",
            required=False,
            default=-104.9903,
            examples=[
                OpenApiExample("Denver", value=-104.9903),
                OpenApiExample("Los Angeles", value=-118.2437),
            ],
        ),
        OpenApiParameter(
            name="geometry_every",
            type=int,
            location=OpenApiParameter.QUERY,
            description="Return every nth route coordinate in the response. Default 50. Use 1 for full detail.",
            required=False,
            default=50,
            examples=[
                OpenApiExample("Default", value=50),
                OpenApiExample("Full detail", value=1),
            ],
        ),
        OpenApiParameter(
            name="route_sample_every",
            type=int,
            location=OpenApiParameter.QUERY,
            description="Sample every nth OSRM point for fuel-station matching. Default 50 (ROUTE_SAMPLE_EVERY).",
            required=False,
            default=50,
            examples=[
                OpenApiExample("Default", value=50),
                OpenApiExample("Faster", value=100),
            ],
        ),
    ],
    responses={
        200: RoutePlanResponseSerializer,
        400: OpenApiResponse(response=ErrorSerializer, description="Invalid or missing parameters"),
        422: OpenApiResponse(response=ErrorSerializer, description="Route cannot be completed with available fuel stations"),
        502: OpenApiResponse(response=ErrorSerializer, description="External routing API failure"),
        503: OpenApiResponse(response=ErrorSerializer, description="Fuel station data not loaded"),
    },
    tags=["Route Planning"],
)
@api_view(["GET"])
def plan_route(request: Request) -> Response:
    try:
        start_lng, start_lat, start_label = _resolve_location(request.query_params, "start")
        end_lng, end_lat, end_label = _resolve_location(request.query_params, "end")
        geometry_every = _parse_geometry_every(request.query_params)
        route_sample_every = _parse_route_sample_every(request.query_params)
    except ValueError as exc:
        return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
    except Exception as exc:
        return Response({"error": f"Geocoding failed: {exc}"}, status=status.HTTP_400_BAD_REQUEST)

    try:
        route = get_route(start_lng, start_lat, end_lng, end_lat)
    except Exception as exc:
        return Response({"error": f"Routing failed: {exc}"}, status=status.HTTP_502_BAD_GATEWAY)

    route_points = build_route_index(route["geometry"], route_sample_every)
    min_lat, max_lat, min_lng, max_lng = route_bounding_box(route_points)

    stations_qs = FuelStation.objects.filter(
        latitude__gte=min_lat,
        latitude__lte=max_lat,
        longitude__gte=min_lng,
        longitude__lte=max_lng,
    )

    if not stations_qs.exists():
        return Response(
            {"error": "No fuel stations loaded. Run: python manage.py load_fuel_prices"},
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    nearby = filter_stations_near_route(
        stations_qs,
        route_points,
        settings.ROUTE_CORRIDOR_MILES,
    )

    try:
        fuel_stops, total_fuel_cost = optimize_fuel_stops(
            route["distance_miles"],
            nearby,
        )
    except ValueError as exc:
        return Response({"error": str(exc)}, status=status.HTTP_422_UNPROCESSABLE_ENTITY)

    return Response({
        "start": {"label": start_label, "latitude": start_lat, "longitude": start_lng},
        "end": {"label": end_label, "latitude": end_lat, "longitude": end_lng},
        "route": {
            "distance_miles": round(route["distance_miles"], 2),
            "duration_hours": round(route["duration_hours"], 2),
            "geometry": {
                "type": "LineString",
                "coordinates": sample_coordinates(route["geometry"], geometry_every),
            },
        },
        "fuel_stops": fuel_stops,
        "total_fuel_cost": total_fuel_cost,
        "assumptions": {
            "max_range_miles": settings.MAX_RANGE_MILES,
            "mpg": settings.MPG,
            "starts_with_full_tank": True,
        },
    })
