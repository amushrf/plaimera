"""Checks for the Modbus RTU case: FreeModbus on FreeRTOS to Zephyr.

Both firmware images run on the host with their real stacks: FreeModbus on the
FreeRTOS POSIX port, and Zephyr's Modbus subsystem on native_sim with an
emulated UART. A scenario sends RTU frames and records each answer, so the
comparison is between complete frames, CRC included. No serial hardware, line
timing or cross compiler is involved.
"""
from __future__ import annotations

import importlib.metadata
import importlib.util
import json
import os
import pathlib
import re
import sys

from plaimera.adapters.toolchain import BuildResult, HostPrograms, TestRun, harness_result, run, tool_version
from plaimera.domain.case_checks import CaseChecks
from plaimera.domain.models import sha256_file
from plaimera.stages.migrate.verify.a10_behavior import BehaviorComparator

IMAGES = {"FREEMODBUS": "legacy/build/node_legacy", "ZEPHYR": "zephyr/build/zephyr/zephyr.exe"}
SCENARIOS = ("answers", "input", "holding", "coils", "discrete", "link", "partial", "blocks")
LEGACY_ONLY = r"\b(eMB\w+|xMB\w+|vMB\w+|MB_[A-Z]+|xTaskCreate|FreeRTOS)\b"


class NodeToolchain:
    """Builds one runnable host image per platform."""
    image_label = "host image build"

    def __init__(self, cache):
        self.cache = cache

    def identity(self) -> dict:
        return {"host_cc": tool_version(["cc"]), "make": tool_version(["make"]),
                "cmake": tool_version(["cmake"]), "ninja": tool_version(["ninja"])}

    def _zephyr(self, folder: pathlib.Path) -> tuple:
        missing = [t for t in ("cmake", "ninja") if tool_version([t]) is None]
        missing += [m for m in ("elftools", "jsonschema", "packaging", "pykwalify")
                    if importlib.util.find_spec(m) is None]
        base = self.cache.root / "vendor/zephyr"
        if missing or not base.is_dir():
            return None, f"BLOCKED: missing {', '.join(missing) or base}; see cases/legacy/case3_modbus_freertos2zephyr/README.md"
        env = {"ZEPHYR_BASE": str(base.resolve()), "ZEPHYR_TOOLCHAIN_VARIANT": "host",
               "PYTHONDONTWRITEBYTECODE": "1",      # the pinned tree must stay unchanged
               "PATH": str(pathlib.Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]}
        log = ""
        # Configure every time: Kconfig and devicetree are part of the candidate.
        for cmd in (["cmake", "-GNinja", "-S", ".", "-B", "build", "-DBOARD=native_sim/native/64",
                     "-DZEPHYR_MODULES=", f"-DPython3_EXECUTABLE={sys.executable}",
                     f"-DDTC_OVERLAY_FILE={folder}/harness/native_sim.overlay;{folder}/app.overlay",
                     f"-DEXTRA_CONF_FILE={folder}/harness/native_sim.conf"],
                    ["ninja", "-C", "build"]):
            code, out = run(cmd, folder, env=env)
            log += f"$ {' '.join(cmd)}\n{out}\n"
            if code != 0:
                # Kconfig and devicetree problems are reported without the word "error:".
                cause = [l for l in out.splitlines() if re.search(r"(warning|error|FAILED|undefined)", l, re.I)]
                return False, log + "".join(f"error: {l.strip()}\n" for l in cause[:4] if "error:" not in l)
        return True, log

    def build_board(self, snap, variants) -> BuildResult:
        firmware = self.cache.sync(snap)
        side = IMAGES[snap.platform].split("/")[0]
        folder = firmware / side
        image = firmware / IMAGES[snap.platform]
        image.unlink(missing_ok=True)       # a failed build must not leave an older image behind
        commands = [f"VARIANT={v} build {side}" for v in variants]
        if side == "legacy":
            code, log = run(["make"], folder)
            ok = code == 0
        else:
            ok, log = self._zephyr(folder)
        blocked = next((l for l in log.splitlines() if l.startswith("BLOCKED")), None)
        if blocked:
            return BuildResult(False, blocked, log, {}, {}, commands)
        artifacts = {}
        if ok and image.is_file():
            artifacts["fixture.exe"] = {"path": str(image), "sha256": sha256_file(image),
                                        "bytes": image.stat().st_size}
        return BuildResult(bool(ok and artifacts), None, log, artifacts, {}, commands)

    def build_host(self, snap, programs) -> BuildResult:
        """The rig runs the firmware image itself; there is no separate harness program."""
        result = self.build_board(snap, ["fixture"])
        result.artifacts = {p: dict(result.artifacts["fixture.exe"]) for p in programs} if result.ok else {}
        return result


class NodePrograms(HostPrograms):
    def harness(self, binding, variant, args, out_dir, name, timeout=30) -> TestRun:
        out_dir.mkdir(parents=True, exist_ok=True)
        scenario = args[args.index("--scenario") + 1]
        platform = "FREEMODBUS" if binding == "legacy" else "ZEPHYR"
        image = self.cache.firmware / IMAGES[platform]
        cmd = [str(image), scenario] if binding == "legacy" else [str(image), "-no-rt", f"-scenario={scenario}"]
        code, out = run(cmd, out_dir, timeout=timeout)
        (out_dir / f"{name}.log").write_text(out)
        trace = out_dir / f"{name}.trace.jsonl"
        trace.write_text("".join(l.split("TRACE ", 1)[1] + "\n" for l in out.splitlines() if "TRACE {" in l))
        if code == 0 and not harness_result(trace):
            code = 1
        return TestRun(name, cmd, code, out, trace, None)


def exchanges(trace: pathlib.Path) -> list:
    return [r for r in map(json.loads, pathlib.Path(trace).read_text().splitlines()) if r["event"] == "exchange"]


def canonical_exchanges(scenario, records, permitted=()) -> tuple:
    """(name, request, response) rows; a permitted target answer counts as the legacy answer it replaces."""
    legacy = {(d["exchange"], d["target"]): d["legacy"] for d in permitted
              if d["kind"] == "behavior" and d["scenario"] == scenario}
    return tuple((r["name"], r["request"], legacy.get((r["name"], r["response"]), r["response"]))
                 for r in records if r["event"] == "exchange")


class FrameBehavior(BehaviorComparator):
    def canonicalize_peer_events(self, episode, permitted=()):
        return canonical_exchanges(episode.scenario, episode.peer_events(), permitted)

    def interface(self, episodes):
        return function_table(episodes)


def function_table(episodes) -> dict:
    """Which function codes the node serves: "served", or "illegal function"."""
    table = {}
    for episode in episodes:
        for r in episode.peer_events():
            if r["event"] != "exchange" or not r["response"]:
                continue
            code, answer = r["request"][2:4], r["response"]
            refused = answer[2:4] == f"{int(code, 16) | 0x80:02x}" and answer[4:6] == "01"
            table[code] = "illegal function" if refused else "served"
    return dict(sorted(table.items()))


class Checks(CaseChecks):
    scenarios = frozenset(SCENARIOS)
    concept_stages = {c: ["HOST_TESTS", "BEHAVIOR"] for c in
                      ("START_SERVER", "INPUT_REGISTERS", "HOLDING_REGISTERS", "COILS", "DISCRETE_INPUTS")}

    def make_toolchain(self, cache, sanitize):
        return NodeToolchain(cache)

    def make_programs(self, cache):
        return NodePrograms(cache)

    def make_behavior(self, contract):
        return FrameBehavior()

    def pin(self, spec, vendor):
        return [{"id": "python:build", "kind": "environment",
                 "versions": {d.metadata["Name"]: d.version for d in importlib.metadata.distributions()
                              if d.metadata["Name"] in ("pyelftools", "jsonschema", "packaging", "pykwalify")}}], []

    def static_rules(self, view):
        diags = []
        for rel, text in view.sources.items():
            if rel.startswith("zephyr/"):
                code = re.sub(r"/\*.*?\*/|//[^\n]*", " ", text, flags=re.S)
                diags += [f"legacy symbol {s} in {rel}" for s in sorted(set(re.findall(LEGACY_ONLY, code)))]
        return diags, ["legacy stack symbols"]

    def host_tests(self, verifier, code, case, groups, full, out):
        """Send each scenario to the candidate and compare every answer with the legacy node."""
        groups = list(groups) + ([s for s in SCENARIOS if s not in groups] if full else [])
        deltas = [d for d in case.data("contract")["expected_deltas"] if case.accepts_delta(d)]
        if case.baseline is None:
            return [], ["no legacy baseline to compare with"], {}, []
        diags, blocked, runs, ran = [], [], [], []
        if not groups:
            # A step without observable behavior still has to leave an image that starts and runs.
            done = verifier.programs.harness(self.binding(code.platform), "fixture", ["--scenario", "answers"],
                                             out, "boot")
            runs.append({"test": "boot", "returncode": done.returncode, "trace": str(done.trace)})
            return ([] if done.passed else ["the image does not start: " + done.output.strip()[-200:]]), [], \
                {"runs": runs}, ["image starts"]
        for scenario in groups:
            done = verifier.programs.harness(self.binding(code.platform), "fixture", ["--scenario", scenario],
                                             out, scenario)
            ran.append(f"scenario {scenario}")
            runs.append({"test": scenario, "returncode": done.returncode, "trace": str(done.trace)})
            if not done.passed:
                diags.append(f"{scenario}: the image did not finish the scenario (exit {done.returncode}): "
                             + done.output.strip()[-200:])
                continue
            want = {name: (request, answer) for name, request, answer in case.baseline.contract_for(scenario)}
            for name, request, answer in canonical_exchanges(scenario, exchanges(done.trace), deltas):
                if want.get(name) != (request, answer):
                    diags.append(f"{scenario}: \"{name}\" request {request} answered {answer or 'nothing'}, "
                                 f"the legacy node answers {want.get(name, ('', 'unknown'))[1] or 'nothing'}")
        return diags[:6], blocked, {"runs": runs}, ran

    def conformance(self, case, episodes):
        legacy, target = case.baseline.interface, function_table(episodes)
        diags = [f"function {c}: legacy {legacy.get(c, 'not seen')}, target {target.get(c, 'not seen')}"
                 for c in sorted(set(legacy) | set(target)) if legacy.get(c) != target.get(c)]
        return diags, {"legacy": legacy, "target": target}, ["function code table"]

    def final_check(self, system, snapshot, out):
        answers = {}
        for snap, binding in ((system.case.legacy_project, "legacy"), (snapshot, "zephyr")):
            built = system.toolchain.build_host(snap, ["node"])
            if built.blocked or not built.ok:
                return {"status": "BLOCKED" if built.blocked else "FAIL",
                        "reason": built.blocked or f"{binding} image did not build"}
            done = system.programs.harness(binding, "fixture", ["--scenario", "heldout"], out, f"heldout-{binding}")
            if not done.passed:
                return {"status": "FAIL", "reason": f"{binding} image did not finish the held-out scenario"}
            answers[binding] = [(r["name"], r["response"]) for r in exchanges(done.trace)]
        differ = [a for a, b in zip(answers["legacy"], answers["zephyr"]) if a != b]
        same = answers["legacy"] == answers["zephyr"]
        return {"status": "PASS" if same else "FAIL", "result": {"exchanges": len(answers["legacy"]), "different": differ},
                "check": "scenario heldout (never shown to the repair loop)"}
