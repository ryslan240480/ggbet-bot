"""Walk-forward Poisson rating model and value-bet selection.

The model is deliberately simple and strictly causal: for every match the
probabilities are built only from matches that were already played. Team
strength is an exponentially decayed attack/defence ratio (Dixon-Coles style
without the low-score correction) and market probabilities come from an
independent bivariate Poisson over the goal grid.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

MAX_GOALS = 12
DECAY = 0.97  # per-match decay, ~ 23-match half life
PRIOR_WEIGHT = 6.0  # shrinkage of team ratings towards the league average
MIN_TEAM_MATCHES = 8


@dataclass
class TeamState:
    matches: int = 0
    goals_for: float = 0.0
    goals_against: float = 0.0
    expected_for: float = 0.0
    expected_against: float = 0.0

    def attack(self) -> float:
        return (self.goals_for + PRIOR_WEIGHT) / (self.expected_for + PRIOR_WEIGHT)

    def defence(self) -> float:
        return (self.goals_against + PRIOR_WEIGHT) / (self.expected_against + PRIOR_WEIGHT)

    def decay(self) -> None:
        self.goals_for *= DECAY
        self.goals_against *= DECAY
        self.expected_for *= DECAY
        self.expected_against *= DECAY


@dataclass
class LeagueState:
    home_goals: float = 0.0
    away_goals: float = 0.0
    matches: float = 0.0
    teams: dict[str, TeamState] = field(default_factory=dict)

    def averages(self) -> tuple[float, float]:
        if self.matches < 20:
            return 1.5, 1.15
        return self.home_goals / self.matches, self.away_goals / self.matches

    def team(self, name: str) -> TeamState:
        return self.teams.setdefault(name, TeamState())


def poisson_pmf(lam: float, size: int = MAX_GOALS + 1) -> np.ndarray:
    k = np.arange(size)
    logp = -lam + k * np.log(max(lam, 1e-9)) - np.cumsum(np.log(np.maximum(k, 1)))
    pmf = np.exp(logp)
    return pmf / pmf.sum()


def score_matrix(lam_home: float, lam_away: float) -> np.ndarray:
    return np.outer(poisson_pmf(lam_home), poisson_pmf(lam_away))


def market_probabilities(lam_home: float, lam_away: float) -> dict[str, float]:
    grid = score_matrix(lam_home, lam_away)
    idx = np.arange(grid.shape[0])
    diff = idx[:, None] - idx[None, :]
    total = idx[:, None] + idx[None, :]
    return {
        "home": float(grid[diff > 0].sum()),
        "draw": float(grid[diff == 0].sum()),
        "away": float(grid[diff < 0].sum()),
        "over25": float(grid[total > 2.5].sum()),
        "under25": float(grid[total < 2.5].sum()),
        "grid": grid,  # type: ignore[dict-item]
    }


def asian_handicap_probabilities(grid: np.ndarray, line: float) -> dict[str, tuple[float, float]]:
    """Return (win, push) probabilities for the home and away side of an AH line.

    ``line`` follows football-data convention: the handicap applied to the home
    team (negative means the home team gives goals away). Quarter lines are
    split into the two neighbouring half-lines.
    """
    idx = np.arange(grid.shape[0])
    diff = (idx[:, None] - idx[None, :]).astype(float)
    sub_lines = [line] if abs(line * 2 % 1) < 1e-9 else [line - 0.25, line + 0.25]
    home_win = home_push = away_win = away_push = 0.0
    weight = 1.0 / len(sub_lines)
    for sub in sub_lines:
        adjusted = diff + sub
        home_win += weight * float(grid[adjusted > 0].sum())
        away_win += weight * float(grid[adjusted < 0].sum())
        push = weight * float(grid[np.isclose(adjusted, 0)].sum())
        home_push += push
        away_push += push
    return {"ah_home": (home_win, home_push), "ah_away": (away_win, away_push)}


def _settle_ah(line: float, goal_diff: int, side: str) -> tuple[float, float]:
    """Return (won fraction, pushed fraction) of the stake for an AH bet."""
    sub_lines = [line] if abs(line * 2 % 1) < 1e-9 else [line - 0.25, line + 0.25]
    weight = 1.0 / len(sub_lines)
    won = pushed = 0.0
    for sub in sub_lines:
        margin = goal_diff + sub if side == "ah_home" else -(goal_diff + sub)
        if margin > 0:
            won += weight
        elif margin == 0:
            pushed += weight
    return won, pushed


def demargin_proportional(odds: list[float]) -> list[float]:
    raw = [1.0 / o for o in odds]
    total = sum(raw)
    return [value / total for value in raw]


def demargin_shin(odds: list[float], iterations: int = 60) -> list[float]:
    """Shin (1993) de-margining: removes the favourite-longshot bias better than
    a proportional normalisation."""
    raw = [1.0 / o for o in odds]
    total = sum(raw)
    if total <= 1.0:
        return demargin_proportional(odds)
    low, high = 0.0, 0.4
    for _ in range(iterations):
        z = (low + high) / 2
        probs = [
            (np.sqrt(z**2 + 4 * (1 - z) * r**2 / total) - z) / (2 * (1 - z))
            for r in raw
        ]
        if sum(probs) > 1.0:
            low = z
        else:
            high = z
    z = (low + high) / 2
    probs = [
        (np.sqrt(z**2 + 4 * (1 - z) * r**2 / total) - z) / (2 * (1 - z)) for r in raw
    ]
    scale = sum(probs)
    return [p / scale for p in probs]


ODDS_FIELDS = {
    "home": ("avg_home", "max_home"),
    "away": ("avg_away", "max_away"),
    "over25": ("avg_over25", "max_over25"),
    "under25": ("avg_under25", "max_under25"),
    "ah_home": ("avg_ah_home", "max_ah_home"),
    "ah_away": ("avg_ah_away", "max_ah_away"),
}


def _market_consensus(match, push_prob: float) -> dict[str, float]:
    """Fair win probabilities implied by the average closing prices."""
    probs: dict[str, float] = {}
    trio = [match.avg_home, match.avg_draw, match.avg_away]
    if not any(pd.isna(value) for value in trio):
        fair = demargin_shin([float(value) for value in trio])
        probs["home"], probs["draw"], probs["away"] = fair
    pair = [match.avg_over25, match.avg_under25]
    if not any(pd.isna(value) for value in pair):
        fair = demargin_proportional([float(value) for value in pair])
        probs["over25"], probs["under25"] = fair
    ah_pair = [match.avg_ah_home, match.avg_ah_away]
    if not any(pd.isna(value) for value in ah_pair):
        share = demargin_proportional([float(value) for value in ah_pair])
        # the two sides split the non-push probability mass
        probs["ah_home"] = share[0] * (1.0 - push_prob)
        probs["ah_away"] = share[1] * (1.0 - push_prob)
    return probs


def build_bets(
    matches: pd.DataFrame,
    price: str = "avg",
    prob_source: str = "poisson",
    blend_weight: float = 0.25,
    edge_threshold: float = 0.03,
    min_odds: float = 1.35,
    max_odds: float = 6.0,
    markets: tuple[str, ...] = ("home", "away", "over25", "under25", "ah_home", "ah_away"),
    max_bets_per_match: int = 1,
) -> pd.DataFrame:
    """Walk forward through the matches and emit every value bet found.

    ``prob_source`` selects where the win probability comes from:

    * ``poisson``  - the rolling attack/defence Poisson model only;
    * ``market``   - de-margined average closing prices (market consensus);
    * ``blend``    - ``blend_weight`` * Poisson + (1 - weight) * market.

    ``price`` selects the odds actually taken: ``avg`` (market average close)
    or ``max`` (best price available at close). Each row is one settled bet
    with the effective probability, the taken odds, the model edge and the
    realised settlement (``won``/``pushed`` fractions of the stake).
    """
    leagues: dict[str, LeagueState] = {}
    rows: list[dict[str, object]] = []

    for match in matches.itertuples(index=False):
        state = leagues.setdefault(match.league, LeagueState())
        home_state = state.team(match.home)
        away_state = state.team(match.away)
        lg_home, lg_away = state.averages()

        lam_home = lg_home * home_state.attack() * away_state.defence()
        lam_away = lg_away * away_state.attack() * home_state.defence()
        ready = min(home_state.matches, away_state.matches) >= MIN_TEAM_MATCHES

        if ready:
            model_probs = market_probabilities(lam_home, lam_away)
            grid = model_probs.pop("grid")
            goal_diff = match.home_goals - match.away_goals
            ah_line = getattr(match, "ah_line")
            ah_probs = (
                asian_handicap_probabilities(grid, float(ah_line))
                if pd.notna(ah_line)
                else {}
            )
            push_prob = ah_probs["ah_home"][1] if ah_probs else 0.0
            if ah_probs:
                model_probs["ah_home"] = ah_probs["ah_home"][0]
                model_probs["ah_away"] = ah_probs["ah_away"][0]
            consensus = (
                _market_consensus(match, push_prob) if prob_source != "poisson" else {}
            )

            candidates = []
            for market in markets:
                odds_field = ODDS_FIELDS[market][0 if price == "avg" else 1]
                odds = getattr(match, odds_field)
                if pd.isna(odds) or not (min_odds <= odds <= max_odds):
                    continue
                if market not in model_probs:
                    continue
                if prob_source == "poisson":
                    win_prob = model_probs[market]
                elif market not in consensus:
                    continue
                elif prob_source == "market":
                    win_prob = consensus[market]
                else:
                    win_prob = (
                        blend_weight * model_probs[market]
                        + (1.0 - blend_weight) * consensus[market]
                    )

                if market.startswith("ah_"):
                    won, pushed = _settle_ah(float(ah_line), int(goal_diff), market)
                    push = push_prob
                else:
                    push = 0.0
                    pushed = 0.0
                    if market == "home":
                        won = 1.0 if goal_diff > 0 else 0.0
                    elif market == "away":
                        won = 1.0 if goal_diff < 0 else 0.0
                    elif market == "over25":
                        won = 1.0 if match.home_goals + match.away_goals > 2.5 else 0.0
                    else:
                        won = 1.0 if match.home_goals + match.away_goals < 2.5 else 0.0

                # expected value per unit stake, pushes returned to the player
                edge = win_prob * odds + push - 1.0
                if edge >= edge_threshold:
                    candidates.append(
                        {
                            "date": match.date,
                            "league": match.league,
                            "season": match.season,
                            "match": f"{match.home} - {match.away}",
                            "market": market,
                            # effective probability: prob * odds - 1 == edge
                            "prob": (1.0 + edge) / odds,
                            "odds": float(odds),
                            "edge": edge,
                            "won": won,
                            "pushed": pushed,
                        }
                    )
            candidates.sort(key=lambda row: row["edge"], reverse=True)
            rows.extend(candidates[:max_bets_per_match])

        # update ratings with the realised result
        state.home_goals += match.home_goals
        state.away_goals += match.away_goals
        state.matches += 1
        for team, scored, conceded, exp_for, exp_against in (
            (home_state, match.home_goals, match.away_goals, lam_home, lam_away),
            (away_state, match.away_goals, match.home_goals, lam_away, lam_home),
        ):
            team.decay()
            team.goals_for += scored
            team.goals_against += conceded
            team.expected_for += exp_for
            team.expected_against += exp_against
            team.matches += 1

    bets = pd.DataFrame(rows)
    if bets.empty:
        return bets
    return bets.sort_values("date").reset_index(drop=True)
