"""Download historical odds/results archives from football-data.co.uk.

Data source: https://www.football-data.co.uk/ (CSV per league per season).
Files are cached locally, so re-runs are offline.
"""

import argparse
import os
import time
import urllib.error
import urllib.request

BASE_URL = "https://www.football-data.co.uk/mmz4281/{season}/{league}.csv"

# Greek Super League plus the main European leagues that share the same CSV schema.
LEAGUES = [
    "G1",
    "E0",
    "E1",
    "E2",
    "E3",
    "EC",
    "SC0",
    "SC1",
    "SC2",
    "SC3",
    "D1",
    "D2",
    "I1",
    "I2",
    "SP1",
    "SP2",
    "F1",
    "F2",
    "N1",
    "B1",
    "P1",
    "T1",
]

# Seasons with closing odds and over/under 2.5 markets available.
SEASONS = [f"{y % 100:02d}{(y + 1) % 100:02d}" for y in range(2012, 2025)]

DEFAULT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")


def download(league: str, season: str, out_dir: str, force: bool = False) -> str | None:
    path = os.path.join(out_dir, f"{season}_{league}.csv")
    if os.path.exists(path) and not force and os.path.getsize(path) > 1000:
        return path
    url = BASE_URL.format(season=season, league=league)
    try:
        with urllib.request.urlopen(url, timeout=60) as resp:
            payload = resp.read()
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError) as exc:
        print(f"skip {league} {season}: {exc}")
        return None
    if len(payload) < 1000:
        print(f"skip {league} {season}: empty payload")
        return None
    with open(path, "wb") as fh:
        fh.write(payload)
    print(f"saved {path} ({len(payload)} bytes)")
    time.sleep(0.2)
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", default=DEFAULT_DIR)
    parser.add_argument("--leagues", nargs="*", default=LEAGUES)
    parser.add_argument("--seasons", nargs="*", default=SEASONS)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)
    saved = 0
    for league in args.leagues:
        for season in args.seasons:
            if download(league, season, args.out_dir, args.force):
                saved += 1
    print(f"available files: {saved}")


if __name__ == "__main__":
    main()
