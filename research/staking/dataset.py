"""Loading and normalising football-data.co.uk CSV archives."""

from __future__ import annotations

import glob
import os

import pandas as pd

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")

# Closing-odds columns, with pre-match columns as a fallback for older seasons.
ODDS_COLUMNS = {
    "avg_home": ["AvgCH", "AvgH", "BbAvH", "B365CH", "B365H"],
    "avg_draw": ["AvgCD", "AvgD", "BbAvD", "B365CD", "B365D"],
    "avg_away": ["AvgCA", "AvgA", "BbAvA", "B365CA", "B365A"],
    "max_home": ["MaxCH", "MaxH", "BbMxH", "B365CH", "B365H"],
    "max_away": ["MaxCA", "MaxA", "BbMxA", "B365CA", "B365A"],
    "avg_over25": ["AvgC>2.5", "Avg>2.5", "BbAv>2.5", "B365C>2.5", "B365>2.5"],
    "avg_under25": ["AvgC<2.5", "Avg<2.5", "BbAv<2.5", "B365C<2.5", "B365<2.5"],
    "max_over25": ["MaxC>2.5", "Max>2.5", "BbMx>2.5", "B365C>2.5", "B365>2.5"],
    "max_under25": ["MaxC<2.5", "Max<2.5", "BbMx<2.5", "B365C<2.5", "B365<2.5"],
    "ah_line": ["AHCh", "AHh", "BbAHh"],
    "avg_ah_home": ["AvgCAHH", "AvgAHH", "BbAvAHH", "B365CAHH", "B365AHH"],
    "avg_ah_away": ["AvgCAHA", "AvgAHA", "BbAvAHA", "B365CAHA", "B365AHA"],
    "max_ah_home": ["MaxCAHH", "MaxAHH", "BbMxAHH", "B365CAHH", "B365AHH"],
    "max_ah_away": ["MaxCAHA", "MaxAHA", "BbMxAHA", "B365CAHA", "B365AHA"],
}


def _pick_column(frame: pd.DataFrame, candidates: list[str]) -> pd.Series:
    values = pd.Series([float("nan")] * len(frame), index=frame.index, dtype="float64")
    for name in candidates:
        if name in frame.columns:
            values = values.fillna(pd.to_numeric(frame[name], errors="coerce"))
    return values


def _parse_dates(frame: pd.DataFrame) -> pd.Series:
    dates = pd.to_datetime(frame["Date"], format="%d/%m/%Y", errors="coerce")
    fallback = pd.to_datetime(frame["Date"], format="%d/%m/%y", errors="coerce")
    return dates.fillna(fallback)


def load_matches(data_dir: str = DATA_DIR, leagues: list[str] | None = None) -> pd.DataFrame:
    """Read every cached CSV into one tidy frame sorted by date."""
    frames = []
    for path in sorted(glob.glob(os.path.join(data_dir, "*.csv"))):
        season, league = os.path.basename(path)[:-4].split("_", 1)
        if leagues and league not in leagues:
            continue
        raw = pd.read_csv(path, encoding="latin-1", on_bad_lines="skip")
        if "FTHG" not in raw.columns or "Date" not in raw.columns:
            continue
        raw = raw.dropna(subset=["HomeTeam", "AwayTeam", "FTHG", "FTAG"])
        tidy = pd.DataFrame(
            {
                "date": _parse_dates(raw),
                "league": league,
                "season": season,
                "home": raw["HomeTeam"].astype(str).str.strip(),
                "away": raw["AwayTeam"].astype(str).str.strip(),
                "home_goals": pd.to_numeric(raw["FTHG"], errors="coerce"),
                "away_goals": pd.to_numeric(raw["FTAG"], errors="coerce"),
            }
        )
        for field, candidates in ODDS_COLUMNS.items():
            tidy[field] = _pick_column(raw, candidates)
        frames.append(tidy)

    if not frames:
        raise SystemExit(f"no CSV files found in {data_dir}; run download_data.py first")

    matches = pd.concat(frames, ignore_index=True)
    matches = matches.dropna(subset=["date", "home_goals", "away_goals"])
    matches["home_goals"] = matches["home_goals"].astype(int)
    matches["away_goals"] = matches["away_goals"].astype(int)
    matches = matches.sort_values(["date", "league", "home"]).reset_index(drop=True)
    return matches
