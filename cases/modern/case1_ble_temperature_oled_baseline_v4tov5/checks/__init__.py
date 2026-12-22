"""Checks for the BLE temperature case: STM32F407 + BlueNRG-MS to STM32WB55.

Everything the core must not know lives in this package: the CPU2 image and its
mailbox, ACI commands and their calling contexts, GATT content, the host harness
and the bench. See src/plaimera/domain/case_checks.py for the interface.
"""
from __future__ import annotations

import json
import pathlib
import re
import subprocess
from typing import Optional

from plaimera.adapters.toolchain import HostPrograms, TestRun, fail_lines, harness_result, run
from plaimera.domain.case_checks import CaseChecks
from plaimera.domain.models import Blocked, CheckStatus, Stage, require, sha256_bytes, sha256_file
from plaimera.knowledge import csource
from plaimera.stages.migrate.verify.a02_verifier import parse_map
from plaimera.stages.migrate.verify.a08_replay import ReplayModel, replay_log

from .behavior import BleBehavior, gatt_from_log, start_latency, temp_period
from .replay import AciRules
from .rig import BleRig

FLASH_BASE = 0x08000000


def repo_file_sha256(repo: pathlib.Path, rel: str) -> Optional[str]:
    """SHA-256 of a file of a vendor repository at its checked-out commit: the
    working copy when the sparse checkout has it, else the blob at HEAD (a
    partial clone fetches it on demand)."""
    path = repo / rel
    if path.is_file():
        return sha256_file(path)
    try:
        r = subprocess.run(["git", "-C", str(repo), "cat-file", "-p", f"HEAD:{rel}"],
                           capture_output=True, timeout=300)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return sha256_bytes(r.stdout) if r.returncode == 0 else None


def hooks_from_integration(snap: CodeSnapshot, edits_rel: str) -> str:
    """Which template hooks the candidate's integration edits install, in the
    harness --hooks syntax. The template model needs this to behave like the
    integrated app_ble.c."""
    path = snap.root / edits_rel
    if not path.exists():
        return "none"
    try:
        edits = json.loads(path.read_text()).get("edits", [])
    except json.JSONDecodeError:
        return "none"
    hooks = []
    for e in edits:
        if "Custom_STM_Advertise" in e.get("text", ""):
            if "APP_BLE_Init_2" in e.get("anchor", ""):
                hooks.append("init")
            if "EVT_DISCONN_COMPLETE" in e.get("anchor", ""):
                hooks.append("disconn")
    return ",".join(hooks) if hooks else "none"


def startup_ownership_diagnostics(texts, edits, rules):
    """Conservative token check; startup remains owned by the pinned SDK.

    Include preprocessor lines to catch aliases as well as direct calls. This
    does not preprocess C or prove runtime initialization counts on hardware.
    """
    forbidden = {symbol for rule in rules.values() for symbol in rule.get("forbidden_application_symbols", ())}
    snippets = list(texts.items()) + [(f"integration entry {i} ({entry.get('file')})", entry.get("text", ""))
                                     for i, entry in enumerate(edits, 1)]
    diagnostics = []
    for label, text in snippets:
        tokens = csource.strip(text, preprocessor=False)
        for symbol in sorted(forbidden):
            if re.search(r"\b" + re.escape(symbol) + r"\b", tokens):
                diagnostics.append(f"CPU2 startup ownership: {label} references {symbol}; "
                                   "the pinned SDK owns BLE initialization, so application/integration code must not restart it")
    return diagnostics


class BlePrograms(HostPrograms):
    def probe(self, out: pathlib.Path, startup=False) -> TestRun:
        cmd = [str(self._bin("probe_wb")), "--out", str(out)]
        if startup:cmd += ["--startup-refusal"]
        code, text = run(cmd, out.parent, timeout=60)
        return TestRun("probe_wb", cmd, code, text, None, out)


class Checks(CaseChecks):
    concept_stages = {
        "ADD_GATT_SERVICE": ["HOST_TESTS", "CONFORMANCE"],
        "ADD_GATT_CHAR": ["HOST_TESTS", "CONFORMANCE"],
        "UPDATE_CHAR_VALUE": ["HOST_TESTS", "BEHAVIOR"],
        "ROUTE_STACK_EVENTS": ["HOST_TESTS", "BEHAVIOR"],
        "DECODE_ATTRIBUTE_MODIFIED": ["HOST_TESTS", "BEHAVIOR"],
        "START_ADVERTISING": ["HOST_TESTS", "BEHAVIOR"],
        "APP_TICK": ["HOST_TESTS", "TIMING", "BEHAVIOR"],
    }
    integration_symbols = ("Custom_STM_Advertise",)
    timing_extractors = {"temp_period": temp_period, "start_latency": start_latency}
    scenarios = frozenset({"stream", "refusal", "advretry", "fault", "uptime", "rapid", "wrap", "soak", "startup"})

    # ---- Prepare ---------------------------------------------------------------
    def pin(self, spec, vendor):
        entries, problems = [], []
        cpu2 = spec["cpu2"]
        d = cpu2["doc"]
        notes = vendor / d["repo"] / d["path"]
        if notes.is_file():
            line = notes.read_text(errors="replace").splitlines()[d["line"] - 1]
            if d["text"] not in line:
                problems.append(f"CPU2 release-note anchor moved: {line.strip()!r}")
        if cpu2.get("path") and cpu2.get("sha256"):
            digest = repo_file_sha256(vendor / d["repo"], cpu2["path"])
            if digest is None:
                problems.append(f"CPU2 binary {cpu2['path']} not readable from {d['repo']}")
            elif digest != cpu2["sha256"]:
                problems.append(f"CPU2 binary {cpu2['binary']} has SHA-256 {digest}, pinned {cpu2['sha256']}")
        entries.append({"id": "cpu2:stack", "kind": "cpu2", **{k: v for k, v in cpu2.items() if k != "doc"},
                        "documented_in": f"{d['repo']}/{d['path']}:{d['line']}"})
        return entries, problems

    def protocol_problems(self, protocol):
        if protocol.get("require_cpu2_sfsa") and not self.spec["cpu2"].get("sfsa"):
            return ["protocol requires the CPU2 SFSA option byte read from the board; case.yaml has none"]
        return []

    def readiness_rows(self, protocol):
        if not protocol.get("require_cpu2_sfsa"):
            return []
        return [("CPU2 SFSA option byte", "READY" if self.spec["cpu2"].get("sfsa") else "BLOCKED",
                 "read the option bytes with STM32CubeProgrammer and record SFSA in case.yaml")]

    def build_replay(self, traces, case):
        return ReplayModel.build_replay(traces, AciRules(), case)

    def reference_traces(self, case, verifier):
        """Run the probe application on the host model to record the target
        reference traces, then pin their hash."""
        if getattr(case.rig,"origin",None)=="hil":
            captures=case.rig.config.get("reference_traces",[])
            require(captures,"independent physical CPU2 reference captures are not configured")
            result=[]
            for capture in captures:
                p=pathlib.Path(capture["path"]).resolve()
                require(capture.get("independent_of_reference_solution") is True and len(capture.get("probe_commit",""))==40,"physical replay capture lacks independent probe provenance")
                require(p.is_file() and sha256_file(p)==capture["sha256"],"physical replay capture missing or changed")
                require(capture.get("scope",{}).get("cpu2_sha256")==case.spec["cpu2"]["sha256"],"physical capture CPU2 digest mismatch")
                rows=[json.loads(x) for x in p.read_text().splitlines() if x.strip()]
                require(rows and all(x.get("origin")=="hil" for x in rows),"physical replay capture has another evidence origin")
                result.append({**capture,"path":p,"origin":"hil"})
            return result
        spec = case.spec["reference_traces"]
        require(spec.get("independent_of_reference_solution") is True,
                "reference traces must come from a setup independent of the reference solution (O7)")
        out_dir = case.workdir / "reference_traces"
        out_dir.mkdir(parents=True, exist_ok=True)
        tc = verifier.toolchain
        snap = case.target_project
        res = tc.build_host(snap, [spec["program"]])
        require(res.ok, "probe build failed:\n" + res.log[-2000:])
        programs = BlePrograms(tc.cache)
        out = out_dir / "probe-wb.cmd.jsonl"
        run = programs.probe(out)
        require(run.passed and out.exists(), f"probe run failed: {run.output[-500:]}")
        cold=out_dir/"probe-startup.cmd.jsonl"
        startup=programs.probe(cold,startup=True)
        require(startup.passed and cold.exists(),"startup reference probe failed")
        return [{"path": p, "sha256": sha256_file(p), "origin": spec["origin"],
                 "scope": {"binding": "stm32wb", "contract": case.data("contract")["id"]}} for p in [out,cold]]

    # ---- adapters ----------------------------------------------------------------
    def make_programs(self, cache):
        return BlePrograms(cache)

    def make_physical_rig(self, config, toolchain):
        return BleRig(config, toolchain=toolchain)

    def make_behavior(self, contract):
        return BleBehavior(contract)

    def harness_binding(self, platform):
        """The legacy baseline comes from the unchanged original publisher."""
        return "original" if platform == "F407_BNRG" else self.binding(platform)

    def harness_args(self, snapshot, platform):
        if platform != self.spec["target"]["platform"]:
            return []
        return ["--hooks", hooks_from_integration(snapshot, self.spec["target"]["integration_edits"])]

    # ---- Migrate: verification ----------------------------------------------------
    def variants(self, scoped):
        return ["fixture"] if scoped else ["fixture", "live"]

    def host_programs(self, platform, variants):
        return ["test_core"] + [f"harness_{self.binding(platform)}_{v}" for v in variants]

    def image_checks(self, case, rules, board, target):
        """Mailbox sections inside shared RAM; image below the CPU2 stack and the SFSA."""
        diags, evidence = [], {}
        if not target:
            return diags, evidence, ["map checks"]
        crit = {"require_cpu2_sfsa": case.protocol["require_cpu2_sfsa"], "cpu2": self.spec["cpu2"]}
        for v, mp in board.maps.items():
            m = parse_map(mp)
            rule = rules["MAILBOX_IN_SHARED_RAM"]
            lo = int(rule["origin"], 16)
            hi = lo + int(rule["length"], 16)
            for sec in rule["sections"]:
                if sec not in m["sections"]:
                    diags.append(f"{v}: section {sec} missing from the map")
                    continue
                addr, size = m["sections"][sec]
                if not (lo <= addr and addr + size <= hi):
                    diags.append(f"{v}: {sec} at 0x{addr:08x}+0x{size:x} outside {rule['region']}")
            evidence[f"{v}_mailbox"] = {s: [hex(x) for x in m["sections"].get(s, (0, 0))]
                                        for s in rule["sections"]}
            binfile = board.artifacts.get(f"{v}.bin")
            if binfile:
                end = FLASH_BASE + binfile["bytes"]
                limit = int(crit["cpu2"]["install_address"], 16)
                evidence[f"{v}_image_end"] = hex(end)
                if end > limit:
                    diags.append(f"{v}: image ends at 0x{end:08x}, above the CPU2 stack at 0x{limit:08x}")
                if crit["cpu2"].get("sfsa"):
                    sfsa = FLASH_BASE + (int(str(crit["cpu2"]["sfsa"]), 16) << 12)
                    if end > sfsa:
                        diags.append(f"{v}: image ends above SFSA 0x{sfsa:08x}")
                elif crit["require_cpu2_sfsa"]:
                    raise Blocked("SFSA option byte not recorded; required by the protocol")
        return diags, evidence, ["map checks"]

    def static_first(self, view):
        return startup_ownership_diagnostics(view.sources, view.edits, view.rules), ["CPU2 startup ownership"]

    def static_rules(self, view):
        """ACI commands may not run in interrupt context; tasks that send them must be registered."""
        k = view.case.data("knowledge")
        tf = k["template_facts"]
        diags, names = [], []
        roots = set()
        for fname, c in view.calls:
            for r in tf["isr_roots"]:
                if r["kind"] == "callback_argument" and c.callee == r["function"]:
                    cond = r.get("when_argument")
                    if len(c.args) > r["argument"] and (
                            cond is None or (len(c.args) > cond["index"] and c.args[cond["index"]] == cond["equals"])):
                        roots.add(c.args[r["argument"]].lstrip("&"))
        roots |= {r["name"] for r in tf["isr_roots"] if r["kind"] == "function" and r["name"] in view.functions}
        roots |= {n for n in view.functions for r in tf["isr_roots"] if r["kind"] == "suffix" and n.endswith(r["suffix"])}
        def unknown_interrupt_calls(root):
            safe={"HAL_GetTick","UTIL_SEQ_SetTask"};seen=set();todo=[(root,[root])];unknown=[]
            while todo:
                name,path=todo.pop()
                if name in seen or name in safe or name in view.api:continue
                seen.add(name)
                if name not in view.functions:unknown.append(" -> ".join(path));continue
                todo += [(c.callee,path+[c.callee]) for c in view.functions[name][1].calls]
            return unknown
        for r in sorted(roots):
            unresolved=unknown_interrupt_calls(r)
            require(not unresolved or bool(view.reach(r)),"unresolved interrupt call path: "+"; ".join(unresolved))
            for cmd, path in sorted(view.reach(r).items()):
                diags.append(f"ACI command {cmd} reachable from interrupt root {r}: {' -> '.join(path)}")
        names.append(f"interrupt context rule ({len(roots)} roots)")
        # sequencer tasks that send ACI must be listed
        reg = tf["task_registration"]
        listed = set(tf["aci_task_ids"]) | {
            re.sub(r"[^\w].*$", "", e.get("text", "").strip()) for e in view.edits
            if e.get("anchor") == tf["aci_task_list_anchor"]}
        for fname, c in view.calls:
            if c.callee == reg["function"] and len(c.args) > reg["task_argument"]:
                task_fn = c.args[reg["task_argument"]].strip()
                task_id = re.findall(r"CFG_TASK_\w+", c.args[reg["id_argument"]])
                sent = view.reach(task_fn)
                if sent and not (set(task_id) & listed):
                    diags.append(f"sequencer task {task_fn} ({', '.join(task_id) or '?'}) sends "
                                 f"{sorted(sent)[0]} but is not in CFG_Task_Id_With_HCI_Cmd_t")
        names.append("sequencer task rule")
        # legacy transport symbols and undeclared ACI calls
        for sym in k["legacy_transport_symbols"]:
            if re.search(r"\b" + re.escape(sym) + r"\b", view.texts):
                diags.append(f"legacy transport symbol {sym} in target sources")
        for fname, c in view.calls:
            if c.callee.startswith(("aci_", "hci_")) and c.callee not in view.api and c.callee not in view.functions:
                diags.append(f"{fname} calls {c.callee}, which the target ACI does not declare")
        names.append("transport and API rules")
        return diags, names

    def host_tests(self, verifier, code, case, groups, full, out):
        ran, diags, evidence = [], [], {"runs": []}
        unit = verifier.programs.unit_tests(out)
        ran.append("test_core")
        summary = next((l for l in unit.output.splitlines() if l.startswith("test_core:")), "")
        evidence["runs"].append({"test": "test_core", "returncode": unit.returncode, "summary": summary})
        if not unit.passed:
            diags += fail_lines(unit.output) or [f"test_core exited {unit.returncode}"]
        target = code.platform == case.spec["target"]["platform"]
        binding = self.binding(code.platform)
        groups = list(groups)
        if full:
            for g in ("service", "chars", "update", "link", "cccd", "adv", "scenario:stream", "scenario:refusal", "scenario:advretry", "scenario:fault", "scenario:rapid", "scenario:wrap", "scenario:uptime", "scenario:startup"):
                if g not in groups:
                    groups.append(g)
        hooks = hooks_from_integration(code, case.spec["target"]["integration_edits"]) if target else "none"
        blocked = []
        replay_scope = dict(case.replay_model.scope) if (target and case.replay_model) else None
        for g in groups:
            if g.startswith("scenario:"):
                args = ["--scenario", g.split(":", 1)[1]]
            else:
                args = ["--checks", g]
            if target:
                args += ["--hooks", hooks]
            name = g.replace(":", "-")
            r = verifier.programs.harness(binding, "fixture", args, out, name)
            ran.append(f"harness {binding} {' '.join(args)}")
            entry = {"test": name, "returncode": r.returncode, "trace": str(r.trace), "cmdlog": str(r.cmdlog)}
            if not r.passed:
                diags += [f"{name}: {l}" for l in (fail_lines(r.output) or [f"exit {r.returncode}"])]
            if replay_scope is not None and r.cmdlog and r.cmdlog.exists():
                rep = replay_log(r.cmdlog, case.replay_model, replay_scope)
                entry["replay"] = rep
                if rep["status"] == "BLOCKED":
                    blocked.append(f"{name}: replay line {rep['line']}: {rep['reason']}")
            evidence["runs"].append(entry)
        return diags, blocked, evidence, ran

    def conformance(self, case, episodes):
        eps = [e for e in episodes if e.scenario == "stream"]
        require(eps, "no stream episode for the GATT comparison")
        legacy = case.baseline.interface
        target = gatt_from_log(eps[0].cmdlog)
        deltas = case.criteria_for(Stage.CONFORMANCE)["expected_deltas"]
        allowed = {d["field"] for d in deltas}
        diags = []
        if legacy["services"] != target["services"]:
            diags.append(f"services differ: {legacy['services']} vs {target['services']}")
        require(legacy.get("services") and legacy.get("chars") and target.get("services") and target.get("chars"), "GATT capture is incomplete")
        lc,tc=[dict(x) for x in legacy["chars"]],[dict(x) for x in target["chars"]]
        if "char_evt_mask" in allowed:
            for a,b in zip(lc,tc):
                if a.get("evt_mask")==0 and b.get("evt_mask")==1:b["evt_mask"]=0
        if lc != tc:
            diags.append(f"characteristics differ: {legacy['chars']} vs {target['chars']}")
        la = legacy["adv"][-1] if legacy["adv"] else {}
        ta = target["adv"][-1] if target["adv"] else {}
        if la.get("uuids") != ta.get("uuids"):
            diags.append(f"advertised UUID list differs: {la.get('uuids')} vs {ta.get('uuids')}")
        if la.get("own_addr") != ta.get("own_addr") and "own_addr" not in allowed:
            diags.append(f"own address type {la.get('own_addr')} vs {ta.get('own_addr')} (delta D2 not accepted)")
        if (la.get("imin"), la.get("imax")) != (ta.get("imin"), ta.get("imax")) and "adv_interval" not in allowed:
            diags.append("advertising interval differs (delta D3 not accepted)")
        ran = ["GATT database", "advertising content", "read access in m1 sessions"]
        return diags, \
            {"legacy": legacy, "target": target, "deltas_applied": sorted(allowed),
             "security": "TEMP has no pairing requirement; reads are attempted without pairing"}, ran

    def robustness(self, episodes):
        streams = [e for e in episodes if e.scenario == "stream"]
        sessions = sum(int(e.result.get("sessions", 0)) for e in streams)
        diags = ["fewer than two sessions: reconnection not exercised"] if streams and sessions < 2 else []
        return diags, {"m1_sessions": sessions}

    # ---- Evaluate -------------------------------------------------------------------
    def final_check(self, system, snapshot, out):
        res = system.toolchain.build_host(snapshot, ["harness_wb_live"])
        if res.blocked:
            return {"status": "BLOCKED", "reason": res.blocked}
        if not res.ok:
            return {"status": "FAIL", "reason": "bench harness did not build"}
        hooks = hooks_from_integration(snapshot, self.spec["target"]["integration_edits"])
        done = system.programs.harness("wb", "live", ["--scenario", "stream", "--sessions", "7", "--hooks", hooks],
                                       out, "live")
        return {"status": "PASS" if done.passed else "FAIL", "result": harness_result(done.trace),
                "check": "bench variant, bench scenario (held out from repair)"}
