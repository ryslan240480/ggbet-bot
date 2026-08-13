"""Test Мар'їн's edge-vs-price hypothesis on the archives.

Мар'їн (2010, «Залежність перевагу і суми ставки від коефіцієнта ставки») assumes
that a bettor holds the same expected profit per bet at every price. With the
Kelly stake ``r * B / (k - 1)`` that assumption forces

    r(k) = R * sqrt(k - 1)          (edge grows with the price)
    S(k) = S(2) / sqrt(k - 1)       (stake shrinks with the price)

where ``R`` is the edge at odds 2.0. The hypothesis is testable: split the bet
stream into price buckets, measure the realised edge in each bucket, and fit

    log(edge) = log(R) + beta * log(k - 1)

Мар'їн's model means ``beta = 0.5``; a constant edge across prices means
``beta = 0``; the "fixed profit" variant means ``beta = 1``.

Usage:
    python3 maryin_check.py --tag europe --price max --prob-source market
"""

from __future__ import annotations

import argparse
import os

import numpy as np
import pandas as pd

import dataset
import model

OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")

BUCKETS = [1.2, 1.5, 1.8, 2.2, 2.7, 3.5, 5.0, 8.0, 15.0]


def bucket_table(bets: pd.DataFrame) -> pd.DataFrame:
    """Realised edge per unit staked, per price bucket."""
    lost = 1.0 - bets["won"] - bets["pushed"]
    frame = pd.DataFrame(
        {
            "odds": bets["odds"].to_numpy(),
            "profit": (bets["won"] * (bets["odds"] - 1.0) - lost).to_numpy(),
        }
    )
    frame["bucket"] = pd.cut(frame["odds"], BUCKETS)
    rows = []
    for bucket, group in frame.groupby("bucket", observed=True):
        if len(group) < 100:
            continue
        edge = float(group["profit"].mean())
        mean_odds = float(group["odds"].mean())
        std_error = float(group["profit"].std(ddof=1) / np.sqrt(len(group)))
        rows.append(
            {
                "bucket": str(bucket),
                "bets": len(group),
                "mean_odds": round(mean_odds, 3),
                "realised_edge_pct": round(edge * 100, 2),
                "std_error_pct": round(std_error * 100, 2),
                "maryin_predicted_pct": None,
            }
        )
    return pd.DataFrame(rows)


def fit_beta(table: pd.DataFrame) -> tuple[float, float] | None:
    """Least-squares fit of log(edge) on log(odds - 1). Needs positive edges."""
    usable = table[table["realised_edge_pct"] > 0]
    if len(usable) < 3:
        return None
    x = np.log(usable["mean_odds"].to_numpy() - 1.0)
    y = np.log(usable["realised_edge_pct"].to_numpy() / 100.0)
    beta, intercept = np.polyfit(x, y, 1)
    return float(beta), float(np.exp(intercept))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", default="maryin")
    parser.add_argument("--leagues", nargs="*", default=None)
    parser.add_argument("--price", choices=["avg", "max"], default="max")
    parser.add_argument(
        "--prob-source", choices=["poisson", "market", "blend"], default="market"
    )
    parser.add_argument("--edge-threshold", type=float, default=0.0)
    parser.add_argument("--min-odds", type=float, default=1.2)
    parser.add_argument("--max-odds", type=float, default=15.0)
    parser.add_argument("--out-dir", default=OUT_DIR)
    args = parser.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)
    matches = dataset.load_matches(dataset.DATA_DIR, args.leagues)
    bets = model.build_bets(
        matches,
        price=args.price,
        prob_source=args.prob_source,
        edge_threshold=args.edge_threshold,
        min_odds=args.min_odds,
        max_odds=args.max_odds,
    )
    print(f"matches: {len(matches)}  bets: {len(bets)}")

    table = bucket_table(bets)
    fit = fit_beta(table)
    if fit is not None:
        beta, base_edge = fit
        # Мар'їн's own curve, anchored on the fitted edge at odds 2.0.
        table["maryin_predicted_pct"] = [
            round(base_edge * np.sqrt(row - 1.0) * 100, 2)
            for row in table["mean_odds"]
        ]
        print(table.to_string(index=False))
        print(
            f"fit: edge(k) = {base_edge * 100:.2f}% * (k-1)^{beta:.2f}   "
            f"(Мар'їн: показник 0.50, стала перевага: 0.00)"
        )
    else:
        print(table.to_string(index=False))
        print("fit: недостатньо кошиків із додатною перевагою для оцінки показника")
        beta, base_edge = float("nan"), float("nan")

    table["fitted_beta"] = round(beta, 3)
    table["fitted_edge_at_odds2_pct"] = round(base_edge * 100, 3)
    path = os.path.join(args.out_dir, f"maryin_{args.tag}.csv")
    table.to_csv(path, index=False)
    print(f"saved {path}")


if __name__ == "__main__":
    main()
