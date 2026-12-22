"""A2: migration verification (Verifier.verify).

    require(not hardware or scope is None)
    for check in [BUILD, STATIC, HOST_TESTS]: run_check; stop at the first non-PASS
    if hardware: episodes = run_hil(...); attach; stop if blocked
        for check in [BEHAVIOR, TIMING, CONFORMANCE, ROBUSTNESS]: run_check; stop
    scope_passed and all_required_checks_passed are derived by Feedback

run_check turns missing evidence, a failed require(), a timeout or an
internal error into BLOCKED; nothing missing ever becomes PASS. Each stage
reports the tests that actually ran. Scope limits functional coverage only:
BUILD always compiles and links the whole project, and the execution-context
and memory rules of STATIC always cover the whole project.

Stage contents. Items marked * come from the case's checks:
  BUILD        firmware images (-Werror on project code), host test programs,
               image checks*, artifact hashes
  STATIC       SPL selection, triggered obligations, target realizations of
               the steps in scope, legacy call accounting (full scope), stack
               and context rules*
  HOST_TESTS   the scoped checks of the steps in scope*. A failed assertion
               makes the stage FAIL even when its log has a replay gap; a
               passing test whose log has a gap makes it BLOCKED.
  BEHAVIOR     A10 against the frozen baseline
  TIMING       A11 for each preregistered spec
  CONFORMANCE  the interface a peer can discover*
  ROBUSTNESS   the protocol's robustness scenarios, plus case conditions*

A protocol may declare a hardware stage not applicable, with a reason. The
stage is then absent from the feedback and named in it; it never counts as
a pass.
"""
from __future__ import annotations

import json
import pathlib
import re
import shutil
import types
from typing import Any, Optional

from ....knowledge import csource
from ....spl.a06_planner import FeatureModel
import yaml

from ....adapters.toolchain import HostPrograms, build_failure_kind, fail_lines
from ....domain.ports import Toolchain
from ....domain.models import (HARDWARE_STAGES, SCOPED_STAGES, Blocked, Case, CheckResult, CheckStatus,
                      CodeSnapshot, Feedback, Stage, require)


def parse_map(path: pathlib.Path) -> dict:
    text = pathlib.Path(path).read_text(errors="replace")
    regions, sections = {}, {}
    for m in re.finditer(r"^(\w+)\s+0x([0-9a-fA-F]+)\s+0x([0-9a-fA-F]+)\s+\w+\s*$", text, re.M):
        regions[m.group(1)] = (int(m.group(2), 16), int(m.group(3), 16))
    for m in re.finditer(r"^(\.?\w+)\s+0x([0-9a-fA-F]+)\s+0x([0-9a-fA-F]+)", text, re.M):
        sections.setdefault(m.group(1), (int(m.group(2), 16), int(m.group(3), 16)))
    return {"regions": regions, "sections": sections}


class Verifier:
    def __init__(self, toolchain: Toolchain, programs: HostPrograms, hil: Any, behavior: Any,
                 timing: Any):
        self.toolchain = toolchain
        self.programs = programs
        self.hil = hil
        self.behavior = behavior
        self.timing = timing
        self._template_cache: dict = {}
        self._api_cache: dict = {}

    # ---- A2 -------------------------------------------------------------------------
    def verify(self, code: CodeSnapshot, case: Case, scope: Optional[tuple] = None,
               hardware: bool = True, plan: Any = None) -> Feedback:
        require(not hardware or scope is None, "hardware checks run only at full scope")
        skipped = case.protocol.get("not_applicable", {}) if hardware else {}
        fb = Feedback(code.revision, scope, hardware, skipped)
        for stage in SCOPED_STAGES:
            result = self.run_check(stage, code, case, scope, plan, fb)
            fb.record(result)
            if result.status != CheckStatus.PASS:
                return fb
        if hardware:
            out = case.workdir / "episodes"
            episodes = self.hil.run_hil(code, list(case.protocol["suite"]), case.rig, case.manifest, out)
            fb.attach(episodes)
            if fb.blocked:
                return fb
            for stage in HARDWARE_STAGES:
                if stage.value in skipped:
                    continue
                result = self.run_check(stage, code, case, scope, plan, fb)
                fb.record(result)
                if result.status != CheckStatus.PASS:
                    return fb
        return fb

    def run_check(self, stage: Stage, code: CodeSnapshot, case: Case, scope: Optional[tuple],
                  plan: Any, fb: Feedback) -> CheckResult:
        fn = getattr(self, f"_{stage.value.lower()}")
        try:
            status, diags, evidence, ran = fn(code, case, scope, plan, fb)
            if status == CheckStatus.PASS and not ran:
                status, diags = CheckStatus.BLOCKED, list(diags) + ["no test of this stage ran"]
        except Blocked as e:
            status, diags, evidence, ran = CheckStatus.BLOCKED, [e.reason], {}, []
        except Exception as e:  # an internal error is missing evidence, never a pass
            status, diags, evidence, ran = CheckStatus.BLOCKED, [f"internal error: {type(e).__name__}: {e}"], {}, []
        return CheckResult(stage=stage, status=status, revision=code.revision, scope=scope,
                           diagnostics=tuple(str(d) for d in diags), evidence=evidence,
                           tests_run=tuple(ran))

    def build_exact(self, code: CodeSnapshot, case: Case) -> CheckResult:
        return self.run_check(Stage.BUILD, code, case, None, None, Feedback(code.revision, None, False))

    # ---- helpers ----------------------------------------------------------------------
    def _evidence_dir(self, case: Case, code: CodeSnapshot, name: str) -> pathlib.Path:
        p = case.workdir / "evidence" / code.revision / name
        p.mkdir(parents=True, exist_ok=True)
        return p

    @staticmethod
    def _steps_in_scope(plan: Any, scope: Optional[tuple]) -> list:
        if plan is None:
            return []
        return [s for s in plan.steps if scope is None or s.id in scope]

    @staticmethod
    def _obligation_ids(knowledge, plan, scope):
        if scope is None or plan is None:
            return {o["id"] for o in knowledge["obligations"]}
        return {s.subject for s in plan.steps if s.id in scope and s.kind == "obligation"}

    def _api(self, case: Case, platform: str) -> set:
        if platform not in self._api_cache:
            names = set()
            for h in case.data("knowledge")["platforms"][platform]["api_headers"]:
                path = case.path("vendor") / h["repo"] / h["path"]
                names |= csource.declared_functions(path.read_text(errors="replace"))
            self._api_cache[platform] = names
        return self._api_cache[platform]

    def _template(self, case: Case) -> dict:
        if "fns" not in self._template_cache:
            tf = case.data("knowledge")["template_facts"]
            root = case.path("vendor") / tf["repo"] / tf["root"]
            fns = {}
            for rel in tf["sources"]:
                for f in csource.functions((root / rel).read_text(errors="replace")):
                    fns[f.name] = f
            self._template_cache["fns"] = fns
        return self._template_cache["fns"]

    @staticmethod
    def _sources(code: CodeSnapshot, case: Case) -> dict:
        side = "legacy" if code.platform == case.spec["legacy"]["platform"] else "target"
        fns, text = {}, {}
        for rel in case.spec[side]["sources"]:
            p = code.root / rel
            if p.exists():
                text[rel] = p.read_text()
                for f in csource.functions(text[rel]):
                    fns[f.name] = (rel, f)
        return {"fns": fns, "text": text}

    # ---- BUILD ------------------------------------------------------------------------------
    @staticmethod
    def _obligation_rules(case: Case) -> dict:
        # Old case bundles kept the check implementations in knowledge.json.
        path = case.spec.get("verification_obligations")
        if path is None:
            return {o["id"]: o["satisfied_by"] for o in case.data("knowledge")["obligations"]}
        rules = yaml.safe_load((case.path("case_dir") / path).read_text())
        ids = {o["id"] for o in case.data("knowledge")["obligations"]}
        require(isinstance(rules, dict) and set(rules) == ids,
                "verification rules do not match the case obligations")
        return rules

    def _build(self, code, case, scope, plan, fb):
        if code.patch_errors:
            return CheckStatus.FAIL, ["patch not applied: " + e for e in code.patch_errors], {}, ["patch"]
        target = code.platform == case.spec["target"]["platform"]
        variants = case.checks.variants(scope is not None)
        label = self.toolchain.image_label
        board = self.toolchain.build_board(code, variants)
        log_dir = self._evidence_dir(case, code, "build")
        (log_dir / "board.log").write_text(board.log)
        logs = {"board": str(log_dir / "board.log")}
        ran = [f"{label} {code.platform} {v}" for v in variants
               if any(f"VARIANT={v}" in command for command in board.commands)]
        if board.blocked:
            return CheckStatus.BLOCKED, [f"{label} not possible: {board.blocked}"], \
                {"log": logs["board"], "logs": logs, "failed_component": "cross"}, ran
        if not board.ok:
            return CheckStatus.FAIL, [f"{label}: " + line for line in (fail_lines(board.log, 10) or ["failed"])], \
                {"log": logs["board"], "logs": logs, "failed_component": "cross",
                 "failure_kind": build_failure_kind(board.log, "cross")}, ran
        saved=log_dir/"artifacts"
        saved.mkdir(exist_ok=True)
        for name,artifact in board.artifacts.items():
            dst=saved/name
            shutil.copy2(artifact["path"],dst)
            artifact["path"]=str(dst)
        warnings = [l for l in board.log.splitlines() if "warning:" in l]
        programs = case.checks.host_programs(code.platform, variants)
        host_artifacts = {}
        if programs:
            host = self.toolchain.build_host(code, programs)
            (log_dir / "host.log").write_text(host.log)
            logs["host"] = str(log_dir / "host.log")
            if host.blocked:
                return CheckStatus.BLOCKED, [f"host build not possible: {host.blocked}"], \
                    {"log": logs["host"], "logs": logs, "failed_component": "host"}, ran
            ran.append("host build " + " ".join(programs))
            if not host.ok:
                return CheckStatus.FAIL, ["host build: " + line for line in (fail_lines(host.log, 10) or ["failed"])], \
                    {"log": logs["host"], "logs": logs, "failed_component": "host",
                     "failure_kind": build_failure_kind(host.log, "host")}, ran
            warnings += [l for l in host.log.splitlines() if "warning:" in l]
            host_artifacts = host.artifacts
        diags, evidence = [], {"artifacts": board.artifacts, "host_programs": host_artifacts, "logs": logs}
        if warnings:
            diags.append(f"{len(warnings)} compiler warnings: {warnings[0].strip()}")
        more, found, names = case.checks.image_checks(case, self._obligation_rules(case), board, target)
        diags += more
        evidence.update(found)
        status = CheckStatus.PASS if not diags else CheckStatus.FAIL
        return status, diags, evidence, ran + names

    # ---- STATIC -----------------------------------------------------------------------------
    def _static(self, code, case, scope, plan, fb):
        k = case.data("knowledge")
        diags, ran = [], []
        fm = FeatureModel(case.data("feature_model"))
        sel = set(case.features())
        diags += fm.structural_problems(sel) + fm.capability_problems(sel, set(case.spec["target_capabilities"]))
        ran.append("SPL constraints")
        src = self._sources(code, case)
        fns = src["fns"]
        target = code.platform == case.spec["target"]["platform"]
        api = self._api(case, code.platform)

        def reach(root: str) -> dict:
            """Stack API functions reachable from root: {function: path}."""
            found, seen, stack = {}, set(), [(root, [root])]
            while stack:
                name, path = stack.pop()
                if name in seen:
                    continue
                seen.add(name)
                if name in api:
                    found.setdefault(name, path)
                    continue
                if name in fns:
                    for c in fns[name][1].calls:
                        stack.append((c.callee, path + [c.callee]))
            return found

        all_calls = [(fname, c) for fname, (_, f) in fns.items() for c in f.calls]
        if target:
            edits = self._integration_edits(code, case)
            # obligations: all triggered ones at full scope, those in scope otherwise
            steps = self._steps_in_scope(plan, scope)
            obl_ids = self._obligation_ids(k, plan, scope)
            rules = self._obligation_rules(case)
            texts = "\n".join(src["text"].values())
            view = types.SimpleNamespace(code=code, case=case, scope=scope, sources=src["text"], texts=texts,
                                         functions=fns, calls=all_calls, api=api, edits=edits, rules=rules,
                                         reach=reach)
            more, names = case.checks.static_first(view)
            diags += more
            ran += names
            for ob in k["obligations"]:
                if ob["id"] not in obl_ids:
                    continue
                rule = rules[ob["id"]]
                if rule["kind"] == "template_call_order":
                    caller = self._template(case).get(rule["caller"])
                    seq = [c.callee for c in caller.calls] if caller else []
                    pos = [seq.index(x) if x in seq else -1 for x in rule["callees"]]
                    if -1 in pos or pos != sorted(pos):
                        diags.append(f"obligation {ob['id']}: template initialization order is incomplete or incorrect")
                elif rule["kind"] == "integration_edit":
                    if not self._has_insertion(rule, edits):
                        diags.append(f"obligation {ob['id']}: required SDK declaration missing or misplaced")
                elif rule["kind"] == "file_contains":
                    text = src["text"].get(rule["file"])
                    if text is None:
                        path = code.root / rule["file"]
                        text = path.read_text() if path.is_file() else ""
                    for pattern in rule["patterns"]:
                        if not re.search(pattern, text, re.M):
                            diags.append(self._configuration_failure(ob, pattern))
                            break
                elif rule["kind"] == "map_sections_in_region":
                    build = fb.result_for(Stage.BUILD)
                    if build is None or build.status != CheckStatus.PASS:
                        diags.append(f"obligation {ob['id']}: no passing BUILD map check for this revision")
                ran.append(f"obligation {ob['id']}")
            # realizations of the mapping steps in scope
            for s in steps:
                if s.kind != "mapping":
                    continue
                for ref in s.target_refs:
                    b = next(x for x in k["bindings"] if f"binding:{x['platform']}:{x['concept']}" == ref)
                    if b.get("provided_by"):
                        continue
                    for real in b["realization"]:
                        if not re.search(r"\b" + re.escape(real) + r"\b", texts):
                            diags.append(f"{s.id}: required target operation missing")
                            break
                ran.append(f"realization {s.id}")
            more, names = case.checks.static_rules(view)
            diags += more
            ran += names
        # full scope: every legacy stack call site is accounted for by some mapping
        if scope is None and plan is not None:
            legacy_api = self._api(case, case.spec["legacy"]["platform"])
            legacy_src = self._sources(case.legacy_project, case)
            covered = {r for b in k["bindings"] if b["platform"] == case.spec["legacy"]["platform"]
                       for r in b["realization"]}
            for fname, (_, f) in legacy_src["fns"].items():
                for c in f.calls:
                    if c.callee in legacy_api and c.callee not in covered:
                        diags.append(f"legacy call {c.callee} in {fname} is not mapped (no approved drop)")
            ran.append("legacy call accounting")
        status = CheckStatus.PASS if not diags else CheckStatus.FAIL
        return status, diags, {"rules": ran}, ran

    @staticmethod
    def _configuration_failure(ob, pattern):
        """Identify a public setting without echoing the check or its expected value."""
        message = f"obligation {ob['id']}: required configuration incomplete"
        key = re.match(r"^\^([A-Za-z_]\w*)=", pattern)
        if key and key[1] in re.findall(r"\b\w+\b", ob["requirement"]):
            return f"{message} ({key[1]})"
        return message

    @staticmethod
    def _has_insertion(rule, edits):
        # A similarly named symbol or a comment cannot satisfy the declaration.
        token = re.compile(r"\b" + re.escape(rule["contains"]) + r"\b")
        return any(e.get("anchor") == rule["anchor"]
                   and ("file" not in rule or e.get("file") == rule["file"])
                   and token.search(csource.strip(e.get("text", ""))) for e in edits)

    @staticmethod
    def _integration_edits(code: CodeSnapshot, case: Case) -> list:
        rel = case.spec["target"].get("integration_edits")
        if not rel:
            return []
        p = code.root / rel
        try:
            return json.loads(p.read_text()).get("edits", [])
        except (OSError, json.JSONDecodeError):
            return []

    # ---- HOST_TESTS ---------------------------------------------------------------------------
    def _host_tests(self, code, case, scope, plan, fb):
        out = self._evidence_dir(case, code, "host_tests")
        groups = []
        for s in (self._steps_in_scope(plan, scope) if plan is not None else []):
            groups += [g for g in s.host_checks if g not in groups]
        diags, blocked, evidence, ran = case.checks.host_tests(
            self, code, case, groups, plan is None or scope is None, out)
        # A test whose own assertion failed is a violation whatever the stack
        # answered; a passing test that relied on an unmodeled answer is no evidence.
        if diags:
            return CheckStatus.FAIL, diags + [f"replay gap: {b}" for b in blocked], evidence, ran
        if blocked:
            return CheckStatus.BLOCKED, blocked, evidence, ran
        return CheckStatus.PASS, diags, evidence, ran

    # ---- hardware stages ---------------------------------------------------------------------
    def _episodes(self, case: Case, fb: Feedback) -> list:
        eps = list(fb.episodes)
        bad = sorted({e.origin for e in eps if not case.accepts_origin(e.origin)})
        require(not bad, f"evidence origin {bad} not accepted by {case.protocol_id}")
        require(case.baseline is not None, "no frozen baseline")
        return eps

    def _behavior(self, code, case, scope, plan, fb):
        eps = self._episodes(case, fb)
        status, diffs = self.behavior.compare_behavior(case.baseline, eps, case.criteria_for(Stage.BEHAVIOR))
        diags = [json.dumps(d)[:400] for d in diffs[:8]]
        return status, diags, {"differences": diffs[:50], "episodes": [e.id for e in eps]}, \
            [f"compare {e.id}" for e in eps if e.scenario in case.protocol["behavior_scenarios"]]

    def _timing(self, code, case, scope, plan, fb):
        eps = [e for e in self._episodes(case, fb) if e.scenario == case.checks.timing_scenario]
        base = [e for e in case.baseline.episodes if e.scenario == case.checks.timing_scenario]
        results, diags, ran, worst = [], [], [], CheckStatus.PASS
        for spec in case.criteria_for(Stage.TIMING)["specs"]:
            extract = case.checks.timing_extractors.get(spec.id)
            require(extract is not None, f"the case extracts no samples for timing claim {spec.id}")
            status, res = self.timing.assess_timing(extract(base), extract(eps), spec,
                                                    (case.baseline.origin, eps[0].origin if eps else ""))
            results.append({**res, "status": status.value})
            ran.append(f"timing {spec.id}")
            if status != CheckStatus.PASS:
                worst = status
                diags.append(f"{spec.id}: effect {res['effect']} interval {res['interval']} "
                             f"bounds {res['bounds']} ({spec.kind}); equivalence or non-inferiority "
                             "not demonstrated")
        return worst, diags, {"results": results}, ran

    def _conformance(self, code, case, scope, plan, fb):
        diags, evidence, ran = case.checks.conformance(case, self._episodes(case, fb))
        return (CheckStatus.PASS if not diags else CheckStatus.FAIL), diags, evidence, ran

    def _robustness(self, code, case, scope, plan, fb):
        eps = self._episodes(case, fb)
        wanted = case.criteria_for(Stage.ROBUSTNESS)["scenarios"]
        got = {e.scenario for e in eps}
        require(set(wanted) <= got, f"robustness scenarios missing: {sorted(set(wanted) - got)}")
        diags = [f"{e.id}: {e.result.get('failures')} harness failures" for e in eps
                 if e.scenario in wanted and e.status != CheckStatus.PASS]
        more, evidence = case.checks.robustness(eps)
        diags += more
        return (CheckStatus.PASS if not diags else CheckStatus.FAIL), diags, \
            {"scenarios": wanted, **evidence}, [f"robustness {s}" for s in wanted]
