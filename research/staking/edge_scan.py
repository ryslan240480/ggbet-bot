"""Scan bet-selection settings and report the realised edge of each variant.

Staking rules cannot create an edge, so before comparing them we need to know
which selection regime is actually positive/negative expected value on the
archive. This script prints that table.
"""

from __future__ import annotations

import argparse
import itertools
import os

import pandas as pd

import dataset
import model

OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--leagues", nargs="*", default=None)
    parser.add_argument("--tag", default="scan")
    parser.add_argument("--prob-sources", nargs="*", default=["poisson", "market", "blend"])
    parser.add_argument("--prices", nargs="*", default=["avg", "max"])
    parser.add_argument("--thresholds", nargs="*", type=float, default=[0.0, 0.02, 0.05])
    parser.add_argument("--out-dir", default=OUT_DIR)
    args = parser.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)
    matches = dataset.load_matches(dataset.DATA_DIR, args.leagues)
    print(f"matches: {len(matches)}")

    rows = []
    for source, price, threshold in itertools.product(
        args.prob_sources, args.prices, args.thresholds
    ):
        bets = model.build_bets(
            matches, price=price, prob_source=source, edge_threshold=threshold
        )
        if bets.empty:
            continue
        lost = 1.0 - bets["won"] - bets["pushed"]
        profit = bets["won"] * (bets["odds"] - 1.0) - lost
        rows.append(
            {
                "prob_source": source,
                "price": price,
                "threshold": threshold,
                "bets": len(bets),
                "mean_odds": round(float(bets["odds"].mean()), 3),
                "model_edge_pct": round(float(bets["edge"].mean() * 100), 2),
                "realised_roi_pct": round(float(profit.mean() * 100), 2),
                "hit_rate": round(float(bets["won"].mean()), 3),
            }
        )
        print(rows[-1])

    table = pd.DataFrame(rows)
    path = os.path.join(args.out_dir, f"edge_scan_{args.tag}.csv")
    table.to_csv(path, index=False)
    print(f"saved {path}")


if __name__ == "__main__":
    main()
