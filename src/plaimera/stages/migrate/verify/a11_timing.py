"""A11: timing assessment (TimingAssessor.assess_timing).

    require(spec.frozen); require(comparable_measurements)
    require(sufficient_valid_samples)
    effect, interval = estimate_effect_and_interval(legacy, target, spec)
    EQUIVALENCE: lower < interval.lower and interval.upper < upper
    NON_INFERIORITY: interval.upper < upper
    return verdict(passed, (effect, interval))

Positive effects mean a slower target. The effect is log(stat(T) / stat(L))
for scale log_ratio and stat(T) - stat(L) for scale difference. The interval
is a percentile bootstrap with independent resampling of the two arms and a
fixed seed: 1 - 2 alpha two-sided for equivalence (the TOST convention), and
the 1 - alpha upper bound for non-inferiority. The implementation pseudocode
warns that percentile intervals are not automatically calibrated for every
statistic and design; that caveat applies here, and samples from one episode
are treated as independent, which the preregistered design must justify or
replace with block resampling.

The case's checks extract the samples from its traces.
"""
from __future__ import annotations

import math
import random
import statistics

from ....domain.models import TimingSpec, require


def _stat(xs: list, name: str) -> float:
    return statistics.median(xs) if name == "median" else statistics.fmean(xs)


def _percentile(xs: list, q: float) -> float:
    xs = sorted(xs)
    k = (len(xs) - 1) * q
    f, c = math.floor(k), math.ceil(k)
    return xs[f] if f == c else xs[f] + (xs[c] - xs[f]) * (k - f)


class TimingAssessor:
    @staticmethod
    def effect(legacy: list, target: list, spec: TimingSpec) -> float:
        sl, st = _stat(legacy, spec.statistic), _stat(target, spec.statistic)
        if spec.scale == "log_ratio":
            return math.log(st / sl)
        return st - sl

    def estimate_effect_and_interval(self, legacy: list, target: list, spec: TimingSpec) -> tuple:
        rng = random.Random(spec.seed)
        boot = []
        for _ in range(spec.resamples):
            l = [rng.choice(legacy) for _ in legacy]
            t = [rng.choice(target) for _ in target]
            boot.append(self.effect(l, t, spec))
        eff = self.effect(legacy, target, spec)
        if spec.kind == "EQUIVALENCE":
            interval = (_percentile(boot, spec.alpha), _percentile(boot, 1 - spec.alpha))
        else:
            interval = (_percentile(boot, 0.0), _percentile(boot, 1 - spec.alpha))
        return eff, interval

    def assess_timing(self, legacy: list, target: list, spec: TimingSpec,
                      origins: tuple = ("", "")) -> tuple:
        require(spec.frozen, f"timing spec {spec.id} is not frozen")
        require(origins[0] == origins[1], f"{spec.id}: legacy samples are {origins[0]}, target "
                                          f"samples are {origins[1]}; measurements not comparable")
        require(len(legacy) >= spec.min_samples and len(target) >= spec.min_samples,
                f"{spec.id}: {len(legacy)} legacy and {len(target)} target samples, need "
                f"{spec.min_samples} each")
        if spec.scale == "log_ratio":
            require(all(x > 0 for x in legacy + target), f"{spec.id}: log ratio needs positive samples")
        eff, interval = self.estimate_effect_and_interval(legacy, target, spec)
        status = spec.decide(interval)
        return status, {"spec": spec.id, "kind": spec.kind, "scale": spec.scale,
                        "statistic": spec.statistic, "effect": round(eff, 6),
                        "interval": [round(interval[0], 6), round(interval[1], 6)],
                        "bounds": [spec.lower, spec.upper], "n": [len(legacy), len(target)],
                        "legacy_stat": _stat(legacy, spec.statistic),
                        "target_stat": _stat(target, spec.statistic), "unit": spec.unit,
                        "origin": origins[1]}
