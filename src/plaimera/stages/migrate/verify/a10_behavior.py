"""A10: behavioural comparison (BehaviorComparator.compare_behavior), and the
frozen baseline it compares against.

    require(complete_behavior_coverage(episodes, criteria))
    for episode in behavior_episodes(episodes):
        reference = baseline.contract_for(episode.scenario)
        observed = canonicalize_peer_events(episode, accepted_deltas)
        differences += unapproved_differences(compare_contract(reference, observed), criteria)
        differences += execution_failures(episode)
    return verdict(not differences, differences)

The case's comparator turns a trace into canonical events and removes only the
nuisance fields its contract declares. The baseline keeps what the legacy
firmware really did, whatever deltas the contract lists. An expected delta is a
permission, not a requirement: once the protocol accepts its approval status,
the target may show the declared value or the legacy one. Everything else that
differs, such as a missing event, a different byte order or an extra event, is
a failure.
"""
from __future__ import annotations

import difflib
from typing import Any, Iterable

from ....domain.models import CheckStatus, Episode, require


class Baseline:
    """Frozen reference behaviour per scenario, from the legacy episodes."""

    def __init__(self, revision: str, contracts: dict, episodes: list, interface: dict, origin: str):
        self.revision = revision
        self._contracts = contracts
        self.episodes = tuple(episodes)
        self.interface = interface
        self.origin = origin

    def contract_for(self, scenario: str) -> tuple:
        require(scenario in self._contracts, f"baseline has no contract for scenario {scenario}")
        return self._contracts[scenario]

    def scenarios(self) -> list:
        return sorted(self._contracts)

    def to_dict(self) -> dict:
        return {"revision": self.revision, "origin": self.origin,
                "contracts": {k: [list(e) for e in v] for k, v in self._contracts.items()},
                "interface": self.interface, "episodes": [e.id for e in self.episodes]}


class BehaviorComparator:
    def canonicalize_peer_events(self, episode: Episode, permitted: Iterable[dict] = ()) -> tuple:
        """Comparable events of one episode. The declared target value of a
        permitted delta is reported as the legacy value it may replace."""
        raise NotImplementedError

    def physical_failures(self, episode: Episode) -> list:
        """Violations of the declared physical fixture, beyond the comparison."""
        return []

    def interface(self, episodes: list) -> dict:
        """What the legacy firmware offers its peer, kept with the baseline."""
        return {}

    @staticmethod
    def compare_contract(reference: tuple, observed: tuple) -> list:
        diffs = []
        sm = difflib.SequenceMatcher(a=reference, b=observed, autojunk=False)
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag == "equal":
                continue
            ref = list(reference[i1:i2])
            obs = list(observed[j1:j2])
            diffs.append({"change": tag, "expected": [list(e) for e in ref[:4]],
                          "observed": [list(e) for e in obs[:4]]})
        return diffs

    @staticmethod
    def execution_failures(episode: Episode) -> list:
        if episode.status == CheckStatus.PASS:
            return []
        return [{"change": "execution_failure", "episode": episode.id,
                 "reason": episode.reason or f"harness reported {episode.result.get('failures')} failures"}]

    @staticmethod
    def complete_behavior_coverage(episodes: list, criteria: dict) -> bool:
        wanted = {s["scenario"]: int(s.get("trials", 1)) for s in criteria["suite"]
                  if s["scenario"] in criteria["scenarios"]}
        have = {}
        for e in episodes:
            if e.status != CheckStatus.BLOCKED:
                have[e.scenario] = have.get(e.scenario, 0) + 1
        return all(have.get(s, 0) >= n for s, n in wanted.items())

    def freeze_baseline(self, legacy: Any, episodes: list, case: Any) -> Baseline:
        """A4 helper: one contract per scenario; repeated trials must agree
        unless the contract declares the variation."""
        nondeterminism = case.data("contract")["nondeterminism"]
        contracts = {}
        for e in episodes:
            require(e.status == CheckStatus.PASS,
                    f"baseline episode {e.id} is {e.status.value}: {e.reason or e.result}")
            require(not self.physical_failures(e),"baseline physical fixture validation failed: "+"; ".join(self.physical_failures(e)))
            canon = self.canonicalize_peer_events(e)
            if e.scenario in contracts:
                require(contracts[e.scenario] == canon,
                        f"baseline trials of {e.scenario} disagree and the contract declares no "
                        "nondeterminism")
            else:
                contracts[e.scenario] = canon
        origins = {e.origin for e in episodes}
        require(len(origins) == 1, f"baseline mixes evidence origins {origins}")
        return Baseline(legacy.revision, contracts, episodes, self.interface(episodes), origins.pop())

    def compare_behavior(self, baseline: Baseline, episodes: list, criteria: dict) -> tuple:
        require(self.complete_behavior_coverage(episodes, criteria),
                "behaviour coverage incomplete for " + ", ".join(criteria["scenarios"]))
        differences = []
        for e in episodes:
            if e.scenario not in criteria["scenarios"]:
                continue
            differences += [{"change":"physical_fixture_violation","reason":x,"episode":e.id} for x in self.physical_failures(e)]
            reference = baseline.contract_for(e.scenario)
            observed = self.canonicalize_peer_events(e, criteria["expected_deltas"])
            for d in self.compare_contract(reference, observed):
                d["episode"] = e.id
                differences.append(d)
            differences += self.execution_failures(e)
        status = CheckStatus.PASS if not differences else CheckStatus.FAIL
        return status, differences
