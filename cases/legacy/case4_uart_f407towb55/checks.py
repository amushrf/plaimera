"""Checks for the UART case. The harness in source/host runs uart_port.c with ST's
own HAL driver and records what a PC on the serial line receives. Both boards must
leave the same record."""
from __future__ import annotations

import json
import pathlib

from plaimera.domain.case_checks import CaseChecks
from plaimera.stages.migrate.verify.a10_behavior import BehaviorComparator

SCENARIOS = ("pins", "settings", "lines", "busy")


def events(trace: pathlib.Path) -> tuple:
    rows = [json.loads(line) for line in pathlib.Path(trace).read_text().splitlines()]
    return tuple(tuple(row.items()) for row in rows if row["event"] != "result")


class SerialBehavior(BehaviorComparator):
    def canonicalize_peer_events(self, episode, permitted=()):
        return events(episode.trace)


class Checks(CaseChecks):
    scenarios = frozenset(SCENARIOS)

    def make_behavior(self, contract):
        return SerialBehavior()

    def host_programs(self, platform, variants):
        return [f"harness_{self.binding(platform)}_{v}" for v in variants]

    def record(self, programs, platform, scenario, out):
        """(events, None), or (None, reason) when the harness did not finish."""
        done = programs.harness(self.binding(platform), "fixture", ["--scenario", scenario], out, scenario)
        return (events(done.trace), None) if done.passed else (None, done.output.strip()[-300:] or "the harness failed")

    def host_tests(self, verifier, code, case, groups, full, out):
        """Compare the scenarios of the steps in scope with the legacy board."""
        if case.baseline is None:
            return [], ["no legacy baseline to compare with"], {}, []
        diags, ran = [], []
        for scenario in SCENARIOS if full else groups:
            seen, problem = self.record(verifier.programs, code.platform, scenario, out)
            ran.append(f"scenario {scenario}")
            if problem:
                diags.append(f"{scenario}: {problem}")
                continue
            for want, got in zip(case.baseline.contract_for(scenario), seen, strict=True):
                wrong = [f"{key} is {json.dumps(value)}, expected {json.dumps(dict(want)[key])}"
                         for key, value in got if dict(want)[key] != value]
                if wrong:
                    diags.append(f"{scenario}: " + "; ".join(wrong))
                    break
        return diags, [], {}, ran

    def final_check(self, system, snapshot, out):
        """Both boards send bytes that no earlier check used."""
        records = []
        for code in (system.case.legacy_project, snapshot):
            program = self.host_programs(code.platform, ["fixture"])
            built = system.toolchain.build_host(code, program)
            seen, problem = self.record(system.programs, code.platform, "heldout", out) if built.ok else \
                (None, f"{program[0]} did not build")
            if problem:
                return {"status": "FAIL", "reason": problem}
            records.append(seen)
        return {"status": "PASS" if records[0] == records[1] else "FAIL", "check": "scenario heldout"}
