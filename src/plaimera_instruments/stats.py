"""Small-sample statistics used by the instruments. Standard library only."""
from __future__ import annotations

from math import comb, sqrt


def wilson_interval(successes: int, n: int, z: float = 1.959964) -> tuple:
    """Wilson score interval for a proportion (95 percent by default). (0, 1) when n is 0."""
    if n <= 0:
        return (0.0, 1.0)
    p = successes / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return (max(0.0, centre - half), min(1.0, centre + half))


def binomial_tail(p: float, n: int, needed: int) -> float:
    """P(at least `needed` successes in n independent trials with success probability p)."""
    return sum(comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(max(0, needed), n + 1))


def mcnemar_exact(only_first: int, only_second: int) -> float:
    """Two-sided exact McNemar p-value from the discordant pair counts. 1.0 with no discordant pairs."""
    n = only_first + only_second
    if n == 0:
        return 1.0
    tail = sum(comb(n, i) for i in range(0, min(only_first, only_second) + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def min_pairs_for_significance(alpha: float = 0.05) -> int:
    """Smallest number of discordant pairs, all in one direction, with exact McNemar p < alpha."""
    n = 1
    while mcnemar_exact(n, 0) >= alpha:
        n += 1
    return n
