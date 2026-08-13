"""Unit tests for the staking simulator and the probability helpers."""

from __future__ import annotations

import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from model import (  # noqa: E402
    asian_handicap_probabilities,
    demargin_proportional,
    demargin_shin,
    market_probabilities,
    poisson_pmf,
    score_matrix,
)
from staking import (  # noqa: E402
    DAlembert,
    Fibonacci,
    FlatDynamic,
    Kelly,
    Martingale,
    Maryin,
    Strategy,
    default_strategies,
    simulate,
)


def sequence(pattern: str) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Build a bet sequence from a W/L/P pattern at odds 2.0 with p = 0.5."""
    won = np.array([1.0 if c == "W" else 0.0 for c in pattern])
    pushed = np.array([1.0 if c == "P" else 0.0 for c in pattern])
    odds = np.full(len(pattern), 2.0)
    probs = np.full(len(pattern), 0.5)
    return odds, probs, won, pushed


def test_poisson_pmf_sums_to_one():
    pmf = poisson_pmf(1.4)
    assert pmf.sum() == pytest.approx(1.0, abs=1e-6)


def test_score_matrix_and_market_probabilities_are_consistent():
    grid = score_matrix(1.5, 1.1)
    assert grid.sum() == pytest.approx(1.0, abs=1e-6)
    probs = market_probabilities(1.5, 1.1)
    assert probs["home"] + probs["draw"] + probs["away"] == pytest.approx(1.0, abs=1e-6)
    assert probs["over25"] + probs["under25"] == pytest.approx(1.0, abs=1e-6)
    assert probs["home"] > probs["away"]


def test_demargin_removes_the_overround():
    odds = [2.10, 3.40, 3.60]
    for probs in (demargin_proportional(odds), demargin_shin(odds)):
        assert sum(probs) == pytest.approx(1.0, abs=1e-6)
        assert all(0.0 < p < 1.0 for p in probs)
    raw = [1.0 / o for o in odds]
    shin = demargin_shin(odds)
    # Shin shifts probability away from the longshot relative to the raw prices.
    assert shin[0] / sum(raw) > raw[0] / sum(raw) or shin[2] < raw[2] / sum(raw)


def test_asian_handicap_half_line_has_no_push():
    grid = score_matrix(1.4, 1.2)
    home_win, home_push = asian_handicap_probabilities(grid, -0.5)["ah_home"]
    assert home_push == pytest.approx(0.0, abs=1e-9)
    assert 0.0 < home_win < 1.0


def test_asian_handicap_whole_line_pushes_on_the_exact_margin():
    grid = score_matrix(1.4, 1.2)
    _, home_push = asian_handicap_probabilities(grid, -1.0)["ah_home"]
    assert home_push > 0.0


def test_asian_handicap_quarter_line_splits_the_stake():
    grid = score_matrix(1.4, 1.2)
    quarter_win, quarter_push = asian_handicap_probabilities(grid, -0.75)["ah_home"]
    half_win, _ = asian_handicap_probabilities(grid, -0.5)["ah_home"]
    whole_win, _ = asian_handicap_probabilities(grid, -1.0)["ah_home"]
    assert quarter_win == pytest.approx((half_win + whole_win) / 2, abs=1e-9)
    assert quarter_push >= 0.0


def test_fixed_flat_stakes_a_share_of_the_starting_bank():
    odds, probs, won, pushed = sequence("WWWW")
    result = simulate(Strategy(name="1%", pct=0.01), odds, probs, won, pushed)
    # Four wins at 2.0 with a constant 10 unit stake.
    assert result.turnover == pytest.approx(40.0)
    assert result.final_bank == pytest.approx(1040.0)
    assert not result.ruined


def test_half_percent_flat_is_exactly_half_of_the_one_percent_flat_risk():
    odds, probs, won, pushed = sequence("LLLLLLLLLL")
    half = simulate(Strategy(name="0.5%", pct=0.005), odds, probs, won, pushed)
    one = simulate(Strategy(name="1%", pct=0.01), odds, probs, won, pushed)
    assert 1000.0 - half.final_bank == pytest.approx((1000.0 - one.final_bank) / 2)
    assert half.max_drawdown == pytest.approx(one.max_drawdown / 2)


def test_dynamic_flat_compounds_on_the_current_bank():
    odds, probs, won, pushed = sequence("WW")
    result = simulate(FlatDynamic(name="dyn 1%", pct=0.01), odds, probs, won, pushed)
    assert result.final_bank == pytest.approx(1000.0 * 1.01 * 1.01)


def test_pushed_bet_returns_the_stake():
    odds, probs, won, pushed = sequence("P")
    result = simulate(Strategy(name="2%", pct=0.02), odds, probs, won, pushed)
    assert result.final_bank == pytest.approx(1000.0)
    assert result.bets == 1


def test_kelly_skips_negative_edge_and_respects_the_cap():
    kelly = Kelly(name="kelly", fraction=1.0, pct=0.0)
    assert kelly.stake(1000.0, 1000.0, 2.0, 0.4) == 0.0
    # Full Kelly on p = 0.6 at odds 2.0 is 20% of the bank.
    assert kelly.stake(1000.0, 1000.0, 2.0, 0.6) == pytest.approx(200.0)
    capped = Kelly(name="kelly cap", fraction=1.0, cap=0.02, pct=0.0)
    assert capped.stake(1000.0, 1000.0, 2.0, 0.6) == pytest.approx(20.0)


def test_martingale_doubles_after_losses_and_resets_after_a_win():
    martingale = Martingale(name="mg", pct=0.01)
    martingale.reset()
    assert martingale.stake(1000.0, 1000.0, 2.0, 0.5) == pytest.approx(10.0)
    martingale.update(-10.0)
    assert martingale.stake(1000.0, 1000.0, 2.0, 0.5) == pytest.approx(20.0)
    martingale.update(-20.0)
    assert martingale.stake(1000.0, 1000.0, 2.0, 0.5) == pytest.approx(40.0)
    martingale.update(40.0)
    assert martingale.stake(1000.0, 1000.0, 2.0, 0.5) == pytest.approx(10.0)


def test_martingale_step_limit_restarts_the_progression():
    martingale = Martingale(name="mg5", pct=0.01, max_steps=3)
    martingale.reset()
    for _ in range(3):
        martingale.update(-1.0)
    assert martingale.stake(1000.0, 1000.0, 2.0, 0.5) == pytest.approx(10.0)


def test_martingale_ruins_on_a_long_losing_streak():
    odds, probs, won, pushed = sequence("L" * 12)
    result = simulate(Martingale(name="mg", pct=0.01), odds, probs, won, pushed)
    assert result.ruined
    assert result.ruin_index is not None and result.ruin_index <= 12
    assert result.longest_losing_streak >= 7


def test_dalembert_and_fibonacci_progressions():
    dalembert = DAlembert(name="da", pct=0.01)
    dalembert.reset()
    dalembert.update(-1.0)
    assert dalembert.stake(1000.0, 1000.0, 2.0, 0.5) == pytest.approx(20.0)
    dalembert.update(1.0)
    assert dalembert.stake(1000.0, 1000.0, 2.0, 0.5) == pytest.approx(10.0)

    fib = Fibonacci(name="fib", pct=0.01)
    fib.reset()
    units = []
    for _ in range(5):
        units.append(fib.stake(1000.0, 1000.0, 2.0, 0.5) / 10.0)
        fib.update(-1.0)
    assert units == [1, 1, 2, 3, 5]


def test_maryin_stake_matches_the_article_table():
    """Мар'їн: stake(k) = S / sqrt(k - 1) with S the 5% stake at odds 2.0."""
    maryin = Maryin(name="maryin", pct=0.05)
    expected = {  # from the table in «Залежність переваги і суми ставки...»
        1.1: 15.81,
        1.2: 11.18,
        1.5: 7.07,
        2.0: 5.00,
        3.0: 3.54,
        5.0: 2.50,
        10.0: 1.67,
        20.0: 1.15,
    }
    for odds, pct_of_bank in expected.items():
        stake = maryin.stake(1000.0, 1000.0, odds, 0.5)
        assert stake == pytest.approx(pct_of_bank * 10.0, abs=0.05)


def test_maryin_matches_kelly_when_the_edge_follows_his_model():
    """With edge r = R * sqrt(k - 1), full Kelly collapses to R / sqrt(k - 1)."""
    base_edge = 0.05
    kelly = Kelly(name="kelly", fraction=1.0, pct=0.0)
    maryin = Maryin(name="maryin", pct=base_edge)
    for odds in (1.5, 2.0, 3.3, 5.0):
        edge = base_edge * (odds - 1.0) ** 0.5
        prob = (1.0 + edge) / odds
        assert kelly.stake(1000.0, 1000.0, odds, prob) == pytest.approx(
            maryin.stake(1000.0, 1000.0, odds, prob), rel=1e-9
        )


def test_maryin_calculator_example_from_the_spreadsheet():
    """kelly_calc.xlsx: base 30 UAH at odds 3.3 gives 30 / sqrt(2.3)."""
    maryin = Maryin(name="maryin", pct=0.03)
    assert maryin.stake(1000.0, 1000.0, 3.3, 0.35) == pytest.approx(19.78, abs=0.01)


def test_maryin_scales_linearly_with_the_base_percentage():
    """The whole price ladder is set by the base at odds 2.0."""
    for odds in (1.1, 1.5, 3.0, 10.0):
        five = Maryin(name="5%", pct=0.05).stake(1000.0, 1000.0, odds, 0.5)
        for pct in (0.005, 0.01):
            scaled = Maryin(name="base", pct=pct).stake(1000.0, 1000.0, odds, 0.5)
            assert scaled == pytest.approx(five * pct / 0.05)


def test_maryin_skips_impossible_prices():
    maryin = Maryin(name="maryin", pct=0.03)
    assert maryin.stake(1000.0, 1000.0, 1.0, 0.9) == 0.0
    assert maryin.stake(1000.0, 1000.0, 0.5, 0.9) == 0.0


def test_maryin_stake_is_capped_by_the_bank():
    # At odds 1.01 the formula asks for 10x the bank; the simulator must clip it.
    odds = np.array([1.01])
    probs = np.array([0.99])
    result = simulate(
        Maryin(name="maryin", pct=1.0), odds, probs, np.array([0.0]), np.array([0.0])
    )
    assert result.final_bank == pytest.approx(0.0)
    assert result.ruined


def test_maryin_dynamic_scales_with_the_current_bank():
    fixed = Maryin(name="fixed", pct=0.03)
    dynamic = Maryin(name="dynamic", pct=0.03, dynamic=True)
    assert fixed.stake(500.0, 1000.0, 3.0, 0.4) == pytest.approx(
        2.0 * dynamic.stake(500.0, 1000.0, 3.0, 0.4)
    )


def test_maryin_is_part_of_the_report_grid():
    names = [s.name for s in default_strategies() if isinstance(s, Maryin)]
    assert len(names) == 10


def test_simulator_stops_betting_once_the_bank_is_busted():
    odds, probs, won, pushed = sequence("L" * 30)
    result = simulate(Strategy(name="50%", pct=0.5), odds, probs, won, pushed)
    assert result.ruined
    assert result.skipped > 0
    assert result.bets + result.skipped == 30


def test_roi_on_turnover_is_independent_of_the_flat_size():
    pattern = "WLLWLWLLWW"
    odds, probs, won, pushed = sequence(pattern)
    rois = {
        pct: simulate(Strategy(name=str(pct), pct=pct), odds, probs, won, pushed).roi
        for pct in (0.005, 0.01, 0.02, 0.03, 0.05)
    }
    assert len(set(round(value, 10) for value in rois.values())) == 1
