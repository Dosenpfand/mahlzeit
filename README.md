# mahlzeit

Sodexo Restaurant Gutscheine Acceptance + Google Maps ratings shown on a map.

## Screenshot

![alt text](screenshot.png "Screenshot")

## Run

1. Create and activate a virtual environment
    ```
    python -m venv venv
    source venv/bin/activate
    ```
2. Install dependencies
    ```
    pip install -r requirements.txt
    ```
3. Set the the environment variable `MAPS_API_KEY` to a valid Google Maps API key e.g. via a `.env` file.
4. Run the scraper with default parameters `python scrape.py` or get a help message about the parameters `python scrape.py --h`
5. Open index.html in a browser


## Live

https://mahlzeit.sad.bz
## Edenred variant

[`edenred/`](edenred/) shows restaurants accepting Edenred (Ticket Restaurant) vouchers in all of Austria, with Google Maps ratings.

```
cd edenred
MAPS_API_KEY=... uv run scrape.py --vienna   # or: pip install httpx && python scrape.py --vienna
python -m http.server               # then open http://localhost:8000
```

The key needs the *Places API (New)* enabled. Google results are cached in `edenred/cache/`, so only new restaurants are looked up on later runs; delete the cache to refresh ratings. Permanently closed places are left out. `--vienna` limits it to Vienna (~1,230 restaurants), which fits within Google's free monthly usage; without it, the first run for all of Austria costs roughly $33.
