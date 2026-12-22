import json
import math
import pathlib
import tempfile
import types
import unittest

from tests import ble_checks
from plaimera.stages.migrate.verify.a10_behavior import Baseline
from plaimera.stages.migrate.verify.a11_timing import TimingAssessor
from plaimera.domain.models import Blocked, CheckStatus, Episode, TimingSpec

BleBehavior = ble_checks("behavior").BleBehavior
start_latency, temp_period = ble_checks("behavior").start_latency, ble_checks("behavior").temp_period

CONTRACT = {"service_uuid": "S", "characteristics": {"TEMP": {"uuid": "T"}, "GOAL": {"uuid": "G"}}}


def episode(tmp, name, events, status=CheckStatus.PASS, origin="host_model"):
    p = pathlib.Path(tmp) / f"{name}.trace.jsonl"
    p.write_text("\n".join(json.dumps(e) for e in events) + "\n")
    return Episode(name, "r", "fixture", 1, "b", origin, status, p, None, {"pass": True})


def ev(t, event, char="", value="", session=1):
    return {"t": t, "event": event, "char": char, "value": value, "session": session}


BASE = [ev(0, "adv", value="F4-T"), ev(1, "connect"), ev(10, "subscribe", "TEMP", "0100"),
        ev(20, "notify", "GOAL", "01"), ev(1020, "notify", "TEMP", "c409"),
        ev(2020, "notify", "TEMP", "f3fd")]


class BehaviorTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cmp = BleBehavior(CONTRACT)
        delta = [{"id": "D1", "kind": "behavior", "event": "adv", "legacy": "F4-T", "target": "WB-T"}]
        self.delta = delta
        ref = self.cmp.canonicalize_peer_events(episode(self.tmp, "l", BASE))
        self.baseline = Baseline("r0", {"fixture": ref}, [], {}, "host_model")
        self.criteria = {"scenarios": ["fixture"], "suite": [{"scenario": "fixture", "trials": 1}],
                         "expected_deltas": delta}

    def test_same_behaviour_with_approved_delta_passes(self):
        target = [dict(e) for e in BASE]
        target[0]["value"] = "WB-T"
        target[4]["t"] = 1090            # timestamps are nuisance fields
        status, diffs = self.cmp.compare_behavior(self.baseline, [episode(self.tmp, "t", target)],
                                                  self.criteria)
        self.assertEqual((status, diffs), (CheckStatus.PASS, []))

    def test_unapproved_delta_and_byte_order_fail(self):
        target = [dict(e) for e in BASE]
        target[0]["value"] = "WB-T"
        target[4]["value"] = "09c4"
        crit = dict(self.criteria, expected_deltas=[])
        status, diffs = self.cmp.compare_behavior(self.baseline, [episode(self.tmp, "t", target)], crit)
        self.assertEqual(status, CheckStatus.FAIL)
        self.assertEqual(len(diffs), 2)

    def test_delta_is_a_permission_not_a_requirement(self):
        for name, permitted, expected in (("F4-T", True, "PASS"), ("F4-T", False, "PASS"),
                                          ("WB-T", True, "PASS"), ("WB-T", False, "FAIL"),
                                          ("other", True, "FAIL")):
            with self.subTest(name=name, permitted=permitted):
                target = [dict(e) for e in BASE]
                target[0]["value"] = name
                crit = dict(self.criteria, expected_deltas=self.delta if permitted else [])
                status, _ = self.cmp.compare_behavior(self.baseline, [episode(self.tmp, "t", target)], crit)
                self.assertEqual(status.value, expected)

    def test_frozen_baseline_keeps_the_legacy_value(self):
        data = {"expected_deltas": self.delta, "nondeterminism": []}
        case = types.SimpleNamespace(data=lambda name: data)
        frozen = self.cmp.freeze_baseline(types.SimpleNamespace(revision="r0"), [episode(self.tmp, "l", BASE)], case)
        self.assertEqual(frozen.contract_for("fixture")[0][3], "F4-T")

    def test_missing_coverage_blocks(self):
        crit = dict(self.criteria, suite=[{"scenario": "fixture", "trials": 2}])
        with self.assertRaises(Blocked):
            self.cmp.compare_behavior(self.baseline, [episode(self.tmp, "t", BASE)], crit)


class TimingTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def test_extractors(self):
        e = episode(self.tmp, "x", BASE)
        self.assertEqual(temp_period([e]), [1000.0])
        self.assertEqual(start_latency([e]), [1010.0])

    def spec(self, kind, scale, lower, upper):
        return TimingSpec("s", "o", kind, scale, "median", lower, upper, 0.05, 500, 5, 3)

    def test_equivalence_on_log_ratio(self):
        a = TimingAssessor()
        spec = self.spec("EQUIVALENCE", "log_ratio", math.log(0.9), math.log(1 / 0.9))
        ok, res = a.assess_timing([100.0, 101, 99, 100, 102, 98], [101.0, 100, 99, 102, 100, 101], spec,
                                  ("host_model", "host_model"))
        self.assertEqual(ok, CheckStatus.PASS)
        bad, _ = a.assess_timing([100.0] * 6, [150.0] * 6, spec, ("host_model", "host_model"))
        self.assertEqual(bad, CheckStatus.FAIL)

    def test_non_inferiority_difference(self):
        a = TimingAssessor()
        spec = self.spec("NON_INFERIORITY", "difference", None, 200.0)
        status, res = a.assess_timing([10.0] * 6, [60.0] * 6, spec, ("hil", "hil"))
        self.assertEqual((status, res["effect"]), (CheckStatus.PASS, 50.0))

    def test_guards(self):
        a = TimingAssessor()
        spec = self.spec("EQUIVALENCE", "log_ratio", -0.1, 0.1)
        with self.assertRaises(Blocked):
            a.assess_timing([1.0] * 3, [1.0] * 6, spec, ("hil", "hil"))         # too few
        with self.assertRaises(Blocked):
            a.assess_timing([1.0] * 6, [1.0] * 6, spec, ("hil", "host_model"))  # not comparable


if __name__ == "__main__":
    unittest.main()
