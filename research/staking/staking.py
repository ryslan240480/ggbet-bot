"""Bankroll management strategies and the bank simulator."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

RUIN_FRACTION = 0.005  # bank below 0.5% of the start counts as a busted account


@dataclass
class Strategy:
    """Base staking strategy: a fixed fraction of the starting bank."""

    name: str
    pct: float = 0.02

    def reset(self) -> None:
        pass

    def stake(self, bank: float, initial_bank: float, odds: float, prob: float) -> float:
        return self.pct * initial_bank

    def update(self, profit: float) -> None:
        pass


@dataclass
class FlatDynamic(Strategy):
    """Fixed percentage of the *current* bank (compounding flat)."""

    def stake(self, bank: float, initial_bank: float, odds: float, prob: float) -> float:
        return self.pct * bank


@dataclass
class Kelly(Strategy):
    """Kelly criterion scaled by ``fraction`` of the full recommendation."""

    fraction: float = 0.25
    cap: float = 1.0

    def stake(self, bank: float, initial_bank: float, odds: float, prob: float) -> float:
        edge = prob * odds - 1.0
        if edge <= 0 or odds <= 1.0:
            return 0.0
        full = edge / (odds - 1.0)
        return min(full * self.fraction, self.cap) * bank


@dataclass
class Maryin(Strategy):
    """Мар'їн (2010): stake = base / sqrt(odds - 1), base is the stake at odds 2.0.

    Derived from the assumption that a bettor keeps the same expected profit per
    bet across prices, i.e. the edge scales as ``R * sqrt(k - 1)``. Substituting
    that edge into the Kelly stake ``r * B / (k - 1)`` gives ``R * B / sqrt(k - 1)``,
    so the rule needs no probability estimate at all — only the price.
    ``pct`` is the base stake at odds 2.0 (the ``S`` of the article).
    """

    dynamic: bool = False

    def stake(self, bank: float, initial_bank: float, odds: float, prob: float) -> float:
        if odds <= 1.0:
            return 0.0
        base = self.pct * (bank if self.dynamic else initial_bank)
        return base / math.sqrt(odds - 1.0)


@dataclass
class Martingale(Strategy):
    """Doubling progression: stake doubles after every loss, resets after a win."""

    multiplier: float = 2.0
    max_steps: int | None = None
    step: int = field(default=0, init=False)

    def reset(self) -> None:
        self.step = 0

    def stake(self, bank: float, initial_bank: float, odds: float, prob: float) -> float:
        return self.pct * initial_bank * self.multiplier**self.step

    def update(self, profit: float) -> None:
        if profit > 0:
            self.step = 0
        elif profit < 0:
            self.step += 1
            if self.max_steps is not None and self.step >= self.max_steps:
                self.step = 0


@dataclass
class DAlembert(Strategy):
    """Mild progression: +1 unit after a loss, -1 unit after a win."""

    units: int = field(default=0, init=False)

    def reset(self) -> None:
        self.units = 0

    def stake(self, bank: float, initial_bank: float, odds: float, prob: float) -> float:
        return self.pct * initial_bank * (1 + self.units)

    def update(self, profit: float) -> None:
        if profit > 0:
            self.units = max(0, self.units - 1)
        elif profit < 0:
            self.units += 1


@dataclass
class Fibonacci(Strategy):
    """Fibonacci progression on losses, two steps back on a win."""

    index: int = field(default=0, init=False)
    _seq: list[int] = field(default_factory=lambda: [1, 1], init=False)

    def reset(self) -> None:
        self.index = 0

    def _unit(self, index: int) -> int:
        while len(self._seq) <= index:
            self._seq.append(self._seq[-1] + self._seq[-2])
        return self._seq[index]

    def stake(self, bank: float, initial_bank: float, odds: float, prob: float) -> float:
        return self.pct * initial_bank * self._unit(self.index)

    def update(self, profit: float) -> None:
        if profit > 0:
            self.index = max(0, self.index - 2)
        elif profit < 0:
            self.index += 1


def default_strategies() -> list[Strategy]:
    """The strategy grid used in the report (article set + the new variants)."""
    strategies: list[Strategy] = []
    for pct in (0.005, 0.01, 0.02, 0.03, 0.05):
        label = f"{pct * 100:g}%".replace(".", ",")
        strategies.append(Strategy(name=f"Флет фікс {label}", pct=pct))
        strategies.append(FlatDynamic(name=f"Флет від банку {label}", pct=pct))
    for fraction in (0.1, 0.25, 0.5, 1.0):
        strategies.append(
            Kelly(name=f"Келлі {fraction:g}", fraction=fraction, pct=0.0)
        )
    strategies.append(
        Kelly(name="Келлі 0.25 з лімітом 2% банку", fraction=0.25, cap=0.02, pct=0.0)
    )
    for pct in (0.005, 0.01, 0.02, 0.03, 0.05):
        label = f"{pct * 100:g}%".replace(".", ",")
        strategies.append(
            Maryin(name=f"Мар'їн фікс (база {label})", pct=pct)
        )
        strategies.append(
            Maryin(
                name=f"Мар'їн від банку (база {label})", pct=pct, dynamic=True
            )
        )
    strategies.append(Martingale(name="Мартінгейл (база 1%)", pct=0.01))
    strategies.append(
        Martingale(name="Мартінгейл ліміт 5 кроків (база 1%)", pct=0.01, max_steps=5)
    )
    strategies.append(DAlembert(name="Д'Аламбер (база 1%)", pct=0.01))
    strategies.append(Fibonacci(name="Фібоначчі (база 1%)", pct=0.01))
    return strategies


@dataclass
class Result:
    name: str
    initial_bank: float
    final_bank: float
    turnover: float
    bets: int
    skipped: int
    roi: float
    profit_pct: float
    max_drawdown: float
    ruined: bool
    ruin_index: int | None
    max_recovery: int
    longest_losing_streak: int
    equity: np.ndarray


def simulate(
    strategy: Strategy,
    odds: np.ndarray,
    probs: np.ndarray,
    won: np.ndarray,
    pushed: np.ndarray,
    initial_bank: float = 1000.0,
    min_stake: float = 1.0,
    keep_equity: bool = True,
) -> Result:
    """Run one bankroll simulation over a fixed sequence of settled bets."""
    strategy.reset()
    bank = initial_bank
    equity = np.empty(len(odds) + 1) if keep_equity else np.empty(0)
    if keep_equity:
        equity[0] = bank
    peak = bank
    max_dd = 0.0
    turnover = 0.0
    placed = skipped = 0
    ruin_index: int | None = None
    streak = worst_streak = 0
    peak_index = 0
    max_recovery = 0

    for i in range(len(odds)):
        if bank > initial_bank * RUIN_FRACTION:
            stake = strategy.stake(bank, initial_bank, float(odds[i]), float(probs[i]))
            stake = min(stake, bank)
            if stake < min_stake:
                stake = min(min_stake, bank) if stake > 0 else 0.0
        else:
            stake = 0.0

        if stake <= 0:
            skipped += 1
            profit = 0.0
        else:
            placed += 1
            turnover += stake
            lost = 1.0 - won[i] - pushed[i]
            profit = stake * (won[i] * (odds[i] - 1.0) - lost)
            bank += profit
            strategy.update(profit)
            if profit < 0:
                streak += 1
                worst_streak = max(worst_streak, streak)
            elif profit > 0:
                streak = 0

        if keep_equity:
            equity[i + 1] = bank
        if bank > peak:
            peak = bank
            max_recovery = max(max_recovery, i - peak_index)
            peak_index = i
        drawdown = 0.0 if peak <= 0 else 1.0 - bank / peak
        max_dd = max(max_dd, drawdown)
        if ruin_index is None and bank <= initial_bank * RUIN_FRACTION:
            ruin_index = i + 1

    return Result(
        name=strategy.name,
        initial_bank=initial_bank,
        final_bank=bank,
        turnover=turnover,
        bets=placed,
        skipped=skipped,
        roi=(bank - initial_bank) / turnover if turnover > 0 else 0.0,
        profit_pct=(bank - initial_bank) / initial_bank,
        max_drawdown=max_dd,
        ruined=ruin_index is not None,
        ruin_index=ruin_index,
        max_recovery=max_recovery,
        longest_losing_streak=worst_streak,
        equity=equity,
    )
