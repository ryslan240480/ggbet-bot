"""Backtest bankroll strategies on football-data.co.uk archives.

Examples
--------
    python3 backtest.py --leagues G1 --tag greece
    python3 backtest.py --tag europe --price max
    python3 backtest.py --tag synthetic --edge-mode synthetic --target-edge 0.02
"""

from __future__ import annotations

import argparse
import json
import os

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import dataset  # noqa: E402
import model  # noqa: E402
import staking  # noqa: E402

OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")


def synthetic_outcomes(
    odds: np.ndarray, target_edge: float, rng: np.random.Generator
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Keep the real odds distribution but draw outcomes with a known edge.

    Every bet gets a true win probability of ``(1 + target_edge) / odds``, i.e.
    the expected value per unit stake is exactly ``target_edge``. This isolates
    the effect of the staking rule from the quality of the picks.
    """
    probs = np.clip((1.0 + target_edge) / odds, 0.0, 0.999)
    won = (rng.random(len(odds)) < probs).astype(float)
    return probs, won, np.zeros(len(odds))


def monte_carlo(
    strategy_factory,
    odds: np.ndarray,
    probs: np.ndarray,
    won: np.ndarray,
    pushed: np.ndarray,
    initial_bank: float,
    runs: int,
    rng: np.random.Generator,
) -> dict[str, float]:
    """Bootstrap the bet order to get a range of outcomes for one strategy."""
    if runs <= 0:
        return {}
    finals = np.empty(runs)
    drawdowns = np.empty(runs)
    ruins = 0
    n = len(odds)
    for run in range(runs):
        idx = rng.integers(0, n, size=n)
        result = staking.simulate(
            strategy_factory(),
            odds[idx],
            probs[idx],
            won[idx],
            pushed[idx],
            initial_bank=initial_bank,
            keep_equity=False,
        )
        finals[run] = result.final_bank
        drawdowns[run] = result.max_drawdown
        ruins += int(result.ruined)
    return {
        "mc_final_p05": float(np.percentile(finals, 5)),
        "mc_final_median": float(np.median(finals)),
        "mc_final_p95": float(np.percentile(finals, 95)),
        "mc_dd_p05": float(np.percentile(drawdowns, 5)),
        "mc_dd_median": float(np.median(drawdowns)),
        "mc_dd_p95": float(np.percentile(drawdowns, 95)),
        "mc_ruin_rate": ruins / runs,
    }


def plot_equity(results: list[staking.Result], path: str, title: str) -> None:
    plt.figure(figsize=(12, 7))
    for result in results:
        plt.plot(result.equity, linewidth=1.2, label=result.name)
    plt.axhline(results[0].initial_bank, color="black", linewidth=0.8, linestyle="--")
    plt.yscale("symlog", linthresh=100)
    plt.xlabel("Номер ставки")
    plt.ylabel("Банк, ₴ (лог. шкала)")
    plt.title(title)
    plt.legend(fontsize=7, ncol=2)
    plt.grid(alpha=0.3)
    plt.tight_layout()
    plt.savefig(path, dpi=130)
    plt.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", default=dataset.DATA_DIR)
    parser.add_argument("--leagues", nargs="*", default=None)
    parser.add_argument("--tag", default="run")
    parser.add_argument("--price", choices=["avg", "max"], default="avg")
    parser.add_argument(
        "--prob-source", choices=["poisson", "market", "blend"], default="blend"
    )
    parser.add_argument("--blend-weight", type=float, default=0.25)
    parser.add_argument("--edge-threshold", type=float, default=0.03)
    parser.add_argument("--max-bets-per-match", type=int, default=1)
    parser.add_argument("--sample-size", type=int, default=0, help="0 = use every bet")
    parser.add_argument(
        "--sample-mode",
        choices=["head", "random"],
        default="random",
        help="how to trim the bet stream to --sample-size (chronology is kept)",
    )
    parser.add_argument("--min-odds", type=float, default=1.35)
    parser.add_argument("--max-odds", type=float, default=6.0)
    parser.add_argument("--initial-bank", type=float, default=1000.0)
    parser.add_argument("--edge-mode", choices=["real", "synthetic"], default="real")
    parser.add_argument("--target-edge", type=float, default=0.02)
    parser.add_argument("--mc-runs", type=int, default=200)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument(
        "--reuse-bets",
        action="store_true",
        help="reuse a previously generated bets_<tag>.csv instead of rebuilding",
    )
    parser.add_argument("--out-dir", default=OUT_DIR)
    args = parser.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)
    rng = np.random.default_rng(args.seed)

    bets_path = os.path.join(args.out_dir, f"bets_{args.tag}.csv")
    if args.reuse_bets and os.path.exists(bets_path):
        matches = None
        bets = pd.read_csv(bets_path, parse_dates=["date"])
        print(f"value bets reused: {len(bets)} <- {bets_path}")
    else:
        matches = dataset.load_matches(args.data_dir, args.leagues)
        print(
            f"matches loaded: {len(matches)} "
            f"({matches.date.min().date()} - {matches.date.max().date()})"
        )
        bets = model.build_bets(
            matches,
            price=args.price,
            prob_source=args.prob_source,
            blend_weight=args.blend_weight,
            edge_threshold=args.edge_threshold,
            min_odds=args.min_odds,
            max_odds=args.max_odds,
            max_bets_per_match=args.max_bets_per_match,
        )
        if bets.empty:
            raise SystemExit("no value bets found - relax the edge threshold")
        bets.to_csv(bets_path, index=False)
        print(f"value bets: {len(bets)} -> {bets_path}")

    bets_available = len(bets)
    if args.sample_size and args.sample_size < len(bets):
        if args.sample_mode == "head":
            bets = bets.iloc[: args.sample_size]
        else:
            keep = rng.choice(len(bets), size=args.sample_size, replace=False)
            bets = bets.iloc[np.sort(keep)]
        bets = bets.reset_index(drop=True)

    odds = bets["odds"].to_numpy()
    if args.edge_mode == "synthetic":
        probs, won, pushed = synthetic_outcomes(odds, args.target_edge, rng)
    else:
        probs = bets["prob"].to_numpy()
        won = bets["won"].to_numpy()
        pushed = bets["pushed"].to_numpy()

    realised_edge = float(
        np.sum(won * (odds - 1.0) - (1.0 - won - pushed)) / len(odds)
    )
    print(
        f"bets used: {len(odds)}, mean odds {odds.mean():.2f}, "
        f"hit rate {won.mean():.3f}, realised edge per unit {realised_edge:+.4f}"
    )

    rows = []
    results = []
    for strategy in staking.default_strategies():
        result = staking.simulate(
            strategy, odds, probs, won, pushed, initial_bank=args.initial_bank
        )
        results.append(result)
        row = {
            "strategy": result.name,
            "bets": result.bets,
            "skipped": result.skipped,
            "turnover": round(result.turnover, 2),
            "final_bank": round(result.final_bank, 2),
            "profit_pct": round(result.profit_pct * 100, 2),
            "roi_pct": round(result.roi * 100, 3),
            "max_dd_pct": round(result.max_drawdown * 100, 1),
            "ruined": result.ruined,
            "ruin_at_bet": result.ruin_index,
            "max_recovery_bets": result.max_recovery,
            "longest_losing_streak": result.longest_losing_streak,
        }
        mc = monte_carlo(
            lambda s=strategy: type(s)(**_strategy_kwargs(s)),
            odds,
            probs,
            won,
            pushed,
            args.initial_bank,
            args.mc_runs,
            rng,
        )
        row.update({key: round(value, 4) for key, value in mc.items()})
        rows.append(row)
        print(
            f"{result.name:38s} final {result.final_bank:10.2f}  ROI {result.roi * 100:6.2f}%"
            f"  maxDD {result.max_drawdown * 100:5.1f}%  ruin {result.ruined}"
        )

    summary = pd.DataFrame(rows)
    summary_path = os.path.join(args.out_dir, f"summary_{args.tag}.csv")
    summary.to_csv(summary_path, index=False)

    plot_equity(
        results,
        os.path.join(args.out_dir, f"equity_{args.tag}.png"),
        f"Криві банку, {len(odds)} ставок, старт {args.initial_bank:.0f} ₴ ({args.tag})",
    )

    meta = {
        "tag": args.tag,
        "leagues": args.leagues or "all",
        "matches": int(len(matches)) if matches is not None else None,
        "date_from": str(bets.date.min().date()),
        "date_to": str(bets.date.max().date()),
        "bets_available": int(bets_available),
        "bets": int(len(odds)),
        "reused_bets": matches is None,
        "price": None if matches is None else args.price,
        "prob_source": None if matches is None else args.prob_source,
        "blend_weight": args.blend_weight
        if (matches is not None and args.prob_source == "blend")
        else None,
        "edge_threshold": None if matches is None else args.edge_threshold,
        "odds_range": [args.min_odds, args.max_odds] if matches is not None else None,
        "sample_mode": args.sample_mode if args.sample_size else None,
        "edge_mode": args.edge_mode,
        "target_edge": args.target_edge if args.edge_mode == "synthetic" else None,
        "mean_odds": round(float(odds.mean()), 3),
        "hit_rate": round(float(won.mean()), 4),
        "realised_edge_per_unit": round(realised_edge, 4),
        "mc_runs": args.mc_runs,
        "initial_bank": args.initial_bank,
    }
    with open(os.path.join(args.out_dir, f"meta_{args.tag}.json"), "w") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=2)
    print(json.dumps(meta, ensure_ascii=False))


def _strategy_kwargs(strategy: staking.Strategy) -> dict[str, object]:
    """Rebuild the constructor arguments of a strategy (for fresh MC copies)."""
    kwargs: dict[str, object] = {"name": strategy.name, "pct": strategy.pct}
    if isinstance(strategy, staking.Kelly):
        kwargs["fraction"] = strategy.fraction
        kwargs["cap"] = strategy.cap
    if isinstance(strategy, staking.Maryin):
        kwargs["dynamic"] = strategy.dynamic
    if isinstance(strategy, staking.Martingale):
        kwargs["multiplier"] = strategy.multiplier
        kwargs["max_steps"] = strategy.max_steps
    return kwargs


if __name__ == "__main__":
    main()
