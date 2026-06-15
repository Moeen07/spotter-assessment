import csv
from concurrent.futures import ThreadPoolExecutor, as_completed

from django.conf import settings
from django.core.management.base import BaseCommand

from routes.models import FuelStation
from routes.utils.geocoding import flush_geocode_cache, geocode_city_state


class Command(BaseCommand):
    help = "Load fuel prices from CSV and geocode station locations."

    def add_arguments(self, parser):
        parser.add_argument(
            "--csv",
            default=str(settings.FUEL_CSV_PATH),
            help="Path to fuel prices CSV file.",
        )
        parser.add_argument(
            "--clear",
            action="store_true",
            help="Delete existing fuel stations before loading.",
        )
        parser.add_argument(
            "--workers",
            type=int,
            default=5,
            help="Parallel geocoding workers.",
        )

    def handle(self, *args, **options):
        csv_path = options["csv"]

        if options["clear"]:
            deleted, _ = FuelStation.objects.all().delete()
            self.stdout.write(f"Deleted {deleted} existing stations.")

        stations = {}
        with open(csv_path, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                key = (
                    int(row["OPIS Truckstop ID"]),
                    row["Truckstop Name"].strip(),
                    row["Address"].strip(),
                    row["City"].strip(),
                    row["State"].strip(),
                )
                price = float(row["Retail Price"])
                if key not in stations or price < stations[key]["retail_price"]:
                    stations[key] = {
                        "opis_id": key[0],
                        "name": key[1],
                        "address": key[2],
                        "city": key[3],
                        "state": key[4],
                        "retail_price": price,
                    }

        self.stdout.write(f"Found {len(stations)} unique stations in CSV.")

        unique_cities = sorted({(s["city"], s["state"]) for s in stations.values()})
        self.stdout.write(f"Geocoding {len(unique_cities)} unique city/state pairs...")

        city_coords = {}
        workers = options["workers"]
        done = 0

        def geocode_pair(pair):
            city, state = pair
            coords = geocode_city_state(city, state)
            return pair, coords

        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = [executor.submit(geocode_pair, pair) for pair in unique_cities]
            for future in as_completed(futures):
                pair, coords = future.result()
                if coords:
                    city_coords[pair] = coords
                done += 1
                if done % 200 == 0:
                    flush_geocode_cache()
                    self.stdout.write(f"  {done}/{len(unique_cities)} geocoded...")

        flush_geocode_cache()

        skipped = 0
        to_create = []
        for data in stations.values():
            coords = city_coords.get((data["city"], data["state"]))
            if not coords:
                skipped += 1
                continue
            lat, lng = coords
            to_create.append(FuelStation(
                opis_id=data["opis_id"],
                name=data["name"],
                address=data["address"],
                city=data["city"],
                state=data["state"],
                retail_price=data["retail_price"],
                latitude=lat,
                longitude=lng,
            ))

        FuelStation.objects.bulk_create(to_create, batch_size=500)
        self.stdout.write(self.style.SUCCESS(
            f"Loaded {len(to_create)} stations ({skipped} skipped due to geocoding failure)."
        ))
