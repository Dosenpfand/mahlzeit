# /// script
# requires-python = ">=3.12"
# dependencies = ["httpx>=0.28"]
# ///
"""Fetch all Austrian Edenred restaurant acceptance points and add Google Maps ratings.

Usage: MAPS_API_KEY=... uv run scrape.py [--vienna]
Google results are cached in cache/google.json, so reruns only query new places.
"""

import argparse
import json
import logging
import math
import os
import sys
from itertools import batched
from pathlib import Path

import httpx

HERE = Path(__file__).parent
CACHE = HERE / "cache" / "google.json"
OUT = HERE / "restaurants.geojson"

EDENRED = "https://searchv2.edenred.com/Home/"
CONTEXT = {"CountryID": "5", "ProductID": "1", "LangueID": "1"}  # Austria, Ticket Restaurant
CENTER, RADIUS_KM = (47.6, 13.8), 500  # covers all of Austria
BATCH = 200  # FindByIds rejects much larger batches

PLACES = "https://places.googleapis.com/v1/"
FIELDS = ["id", "rating", "userRatingCount", "googleMapsUri", "businessStatus", "location"]
MAX_DISTANCE_M = 200  # farther Google results are a different place

VIENNA_ZIPS = {str(z) for z in range(1010, 1240, 10)}  # 1010 … 1230

log = logging.getLogger(__name__)


def fetch_merchants(client: httpx.Client) -> list[dict]:
    resp = client.post(
        "FindBy",
        json={
            "latitude": str(CENTER[0]),
            "longitude": str(CENTER[1]),
            "radius": str(RADIUS_KM),
            "radiusExtension": "0",
            "filters": [{"name": "name", "value": ""}],
            "clientContext": CONTEXT,
        },
    )
    resp.raise_for_status()
    data = resp.json()
    if not data.get("Success"):
        raise RuntimeError(f"Edenred search failed: {data.get('ErrorMessage')}")

    ids = [m["I"] for m in data["Value"]]
    log.info("Edenred: %d locations", len(ids))
    merchants = []
    for batch in batched(ids, BATCH):
        resp = client.post("FindByIds", json={"ids": batch, "clientContext": CONTEXT})
        resp.raise_for_status()
        merchants += resp.json()
    return merchants


def find_place(client: httpx.Client, m: dict) -> dict:
    """Look up a merchant on Google, by its place ID if known, else by text search."""
    if place_id := m.get("placeID"):
        resp = client.get(
            f"/places/{place_id}", headers={"X-Goog-FieldMask": ",".join(FIELDS)}
        )
        if resp.status_code not in (400, 404):  # stale or malformed ID: fall back
            resp.raise_for_status()
            return resp.json()

    resp = client.post(
        "/places:searchText",
        headers={"X-Goog-FieldMask": ",".join(f"places.{f}" for f in FIELDS)},
        json={
            "textQuery": f"{m['Name'].strip()}, {m['Address']}, {m['ZipCode']} {m['CityName']}",
            "pageSize": 1,
            "locationBias": {
                "circle": {
                    "center": {"latitude": m["Lt"], "longitude": m["Lg"]},
                    "radius": 200.0,
                }
            },
        },
    )
    resp.raise_for_status()
    return next(iter(resp.json().get("places", [])), {})


def save_json(path: Path, data) -> None:
    path.parent.mkdir(exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")))
    tmp.replace(path)


def add_ratings(merchants: list[dict], api_key: str) -> dict[str, dict]:
    cache = json.loads(CACHE.read_text()) if CACHE.exists() else {}
    todo = [m for m in merchants if m["Id"] not in cache]
    log.info("Google: %d cached, %d to look up", len(cache), len(todo))

    with httpx.Client(
        base_url=PLACES,
        headers={"X-Goog-Api-Key": api_key},
        transport=httpx.HTTPTransport(retries=3),
        timeout=30,
    ) as client:
        try:
            for i, m in enumerate(todo, 1):
                cache[m["Id"]] = find_place(client, m)
                if i % 100 == 0:
                    log.info("Google: %d/%d", i, len(todo))
                    save_json(CACHE, cache)
        finally:
            save_json(CACHE, cache)  # keep progress on errors / Ctrl-C
    return cache


def distance_m(m: dict, place: dict) -> float:
    """Approximate distance between a merchant and its Google place."""
    loc = place["location"]
    dlat = math.radians(loc["latitude"] - m["Lt"])
    dlng = math.radians(loc["longitude"] - m["Lg"]) * math.cos(math.radians(m["Lt"]))
    return 6_371_000 * math.hypot(dlat, dlng)


def to_feature(m: dict, place: dict) -> dict:
    return {
        "type": "Feature",
        "id": m["Id"],
        "geometry": {
            "type": "Point",
            "coordinates": [round(m["Lg"], 6), round(m["Lt"], 6)],
        },
        "properties": {
            "name": m["Name"].strip(),
            "address": f"{m['Address']}, {m['ZipCode']} {m['CityName']}",
            "category": m.get("mainCategory"),
            "website": m.get("WebSite"),
            "rating": place.get("rating"),
            "ratingCount": place.get("userRatingCount"),
            "mapsUrl": place.get("googleMapsUri"),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--vienna", action="store_true", help="only restaurants in Vienna")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    if not (api_key := os.environ.get("MAPS_API_KEY")):
        sys.exit("Set MAPS_API_KEY to a Google Maps API key with the Places API (New) enabled.")

    with httpx.Client(
        base_url=EDENRED,
        headers={"User-Agent": "mahlzeit (+https://github.com/Dosenpfand/mahlzeit)"},
        transport=httpx.HTTPTransport(retries=3),
        timeout=60,
    ) as client:
        # de-duplicate by ID, drop entries without coordinates
        merchants = list(
            {m["Id"]: m for m in fetch_merchants(client) if m.get("Lt") and m.get("Lg")}.values()
        )
    if args.vienna:
        merchants = [m for m in merchants if str(m.get("ZipCode", "")).strip() in VIENNA_ZIPS]
        log.info("Vienna: %d restaurants", len(merchants))

    places = add_ratings(merchants, api_key)
    features, seen = [], set()
    for m in sorted(merchants, key=lambda m: m["Id"]):
        place = places[m["Id"]]
        if "location" in place and distance_m(m, place) > MAX_DISTANCE_M:
            place = {}  # Google matched the wrong place: show as unrated
        if place.get("businessStatus") == "CLOSED_PERMANENTLY":
            continue
        if place_id := place.get("id"):  # Edenred lists some places several times
            if place_id in seen:
                continue
            seen.add(place_id)
        features.append(to_feature(m, place))
    save_json(OUT, {"type": "FeatureCollection", "features": features})
    log.info("Wrote %d restaurants to %s", len(features), OUT.name)


if __name__ == "__main__":
    main()
