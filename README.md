# Route Planning API

Django API that plans a US driving route, finds cost-optimal fuel stops along the way, and returns total fuel spend.

**Vehicle assumptions:** 500-mile range, 10 MPG, starts with a full tank.

## Setup

```bash
python -m venv venv
source venv/Scripts/activate   # Windows Git Bash
# venv\Scripts\activate        # Windows CMD/PowerShell

pip install -r requirements.txt
cp .env.example .env
python manage.py migrate
python manage.py load_fuel_prices
python manage.py runserver
```

`load_fuel_prices` is required before the API works. It reads the CSV, geocodes station cities (cached to `data/geocode_cache.json`), and loads ~20k stations into SQLite.

## API

**Endpoint:** `GET /api/route/`

| Parameter | Required | Description |
|-----------|----------|-------------|
| `start` | * | Start city, e.g. `Chicago, IL` |
| `end` | * | End city, e.g. `Denver, CO` |
| `start_lat`, `start_lng` | * | Alternative to `start` |
| `end_lat`, `end_lng` | * | Alternative to `end` |
| `geometry_every` | No | Downsample response coordinates (default `50`; use `1` for full detail) |
| `route_sample_every` | No | Internal route sampling for station matching (default from env: `50`) |

\* Provide city name **or** coordinate pair for each end.

**Examples:**

Chicago → Denver (~1,000 mi, faster demo):

```
GET /api/route/?start=Chicago, IL&end=Denver, CO
GET /api/route/?start_lat=41.8781&start_lng=-87.6298&end_lat=39.7392&end_lng=-104.9903
```

Chicago → Los Angeles (~2,000 mi, more fuel stops):

```
GET /api/route/?start=Chicago, IL&end=Los Angeles, CA
GET /api/route/?start_lat=41.8781&start_lng=-87.6298&end_lat=34.0522&end_lng=-118.2437
```

| City | Latitude | Longitude |
|------|----------|-----------|
| Chicago, IL | 41.8781 | -87.6298 |
| Denver, CO | 39.7392 | -104.9903 |
| Los Angeles, CA | 34.0522 | -118.2437 |

**Swagger UI:** http://127.0.0.1:8000/api/docs/

## Response

Returns start/end locations, route distance/duration/geometry (GeoJSON), fuel stops with gallons and cost per stop, total fuel cost, and vehicle assumptions.

## External APIs

| API | Purpose | Calls per request |
|-----|---------|-------------------|
| [OSRM](https://router.project-osrm.org/) | Driving route | 1 |
| [Open-Meteo Geocoding](https://open-meteo.com/en/docs/geocoding-api) | City → coordinates | 0–2 (only when using city names; cached after first lookup) |

Fuel prices come from the bundled CSV, pre-loaded into the database — not fetched at request time.

## Configuration (`.env`)

| Variable | Default | Description |
|----------|---------|-------------|
| `MAX_RANGE_MILES` | `500` | Vehicle range |
| `MPG` | `10` | Fuel efficiency |
| `ROUTE_CORRIDOR_MILES` | `35` | Max distance a station can be from the route |
| `ROUTE_SAMPLE_EVERY` | `50` | Sample every nth OSRM point for station matching |
| `OSRM_BASE_URL` | `https://router.project-osrm.org` | OSRM routing API base URL |
| `GEOCODING_API_URL` | `https://geocoding-api.open-meteo.com/v1/search` | Open-Meteo geocoding endpoint |

## Project structure

```
config/          Django settings & root URLs
routes/
  models.py      FuelStation
  views.py       plan_route API
  urls.py
  serializers.py OpenAPI schemas
  utils/
    routing.py     OSRM
    geocoding.py   Open-Meteo + cache
    geometry.py    Route/station matching
    fuel_optimizer.py  Min-cost fuel stops (DP)
  management/commands/
    load_fuel_prices.py
data/
  fuel-prices-for-be-assessment.csv
```

## Management commands

```bash
python manage.py load_fuel_prices          # Load CSV into DB
python manage.py load_fuel_prices --clear  # Clear and reload
```
