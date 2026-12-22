"""Command line: python3 -m plaimera <command> ...

  fetch      bring the inputs declared by a case into cases/<group>/<case>/artifacts and pin them
  attach     copy a file you already have into the case and pin it
  prepare    A4 (pin, legacy build, baseline, replay model)
  draft      propose API mappings of a case for review; the pipeline never reads them
  retrieve   A3, prints the evidence assembled for each step
  graph      A5, writes graph.json and prints its statistics
  plan       A6, prints the ordered steps
  migrate    A1 with A3, A7, A2 (and A8 to A11 at full scope)
  capture    A12, runs a consented engineering session and stores procedures
  readiness  lists every input the protocol still lacks, without stopping at the first
  predict    A13 on a migrated target
  transfer   A14 for a new platform description
  evaluate   A15 over methods and seeds
  experiment show the planned two-pipeline design
  demo       capture, migrate (rehearsal), readiness (acceptance), predict, transfer
  stage-map  prints the A1 to A15 registry; --write saves it to --out
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
import time

from .domain.models import Blocked, RunOutcome, to_json, require


def _archive_root(case_dir: pathlib.Path) -> pathlib.Path:
    from .stages.prepare.a04_case import CasePreparer

    spec = CasePreparer.load_spec(case_dir)
    return (case_dir / spec["root"] / "runs").resolve()


def _case(args) -> pathlib.Path:
    return pathlib.Path(args.case).resolve()


def _case_file(case_dir: pathlib.Path, given: str | None, folder: str, what: str) -> pathlib.Path:
    """The file named on the command line, or the only one of that kind in the case."""
    if given:
        return pathlib.Path(given)
    found = sorted((case_dir / folder).glob("*.json"))
    require(found, f"case {case_dir.name} has no {what} ({folder}/*.json)")
    require(len(found) == 1, f"case {case_dir.name} has several files in {folder}/; name one")
    return found[0]


def cmd_fetch(args) -> int:
    from .stages.prepare.a04_case import CasePreparer
    from .stages.prepare.acquire import acquire
    case_dir = _case(args)
    rows = acquire(case_dir, CasePreparer.load_spec(case_dir), args.only)
    for name, state, detail in rows:
        print(f"{state:18s} {name}  {detail}", flush=True)
    return 1 if any(state in ("MISSING", "UNPINNED") for _, state, _ in rows) else 0


def cmd_attach(args) -> int:
    from .stages.prepare.a04_case import CasePreparer
    from .stages.prepare.acquire import attach
    case_dir = _case(args)
    print(to_json(attach(case_dir, CasePreparer.load_spec(case_dir), pathlib.Path(args.file), args.name)))
    return 0


def cmd_prepare(args) -> int:
    from .system import assemble
    s = assemble(_case(args), args.protocol, pathlib.Path(args.workdir))
    case = s.prepare()
    print(to_json({"manifest": case.manifest.hash, "legacy": case.legacy_project.revision,
                   "target_seed": case.target_project.revision,
                   "baseline": case.baseline.scenarios(), "baseline_origin": case.baseline.origin,
                   # null: the case checks no replay of vendor-stack commands
                   "replay_transitions": None if case.replay_model is None else len(case.replay_model),
                   "sdk_integration_files": len(case.get("integration_catalog", {})),
                   "sdk_integration_anchors": sum(len(anchors) for anchors in case.get("integration_catalog", {}).values())}))
    return 0


def cmd_draft(args) -> int:
    from .knowledge.drafting import compare, draft, render
    from .stages.prepare.a04_case import CasePreparer
    out = pathlib.Path(args.workdir)
    case = CasePreparer().load(_case(args), args.protocol, out)
    proposal = draft(case, args.keep)
    comparison = compare(proposal, case) if args.compare else None
    if comparison:
        proposal["comparison"] = comparison
    text = render(proposal, comparison)
    (out / "mappings.draft.json").write_text(json.dumps(proposal, indent=1) + "\n")
    (out / "mappings.draft.md").write_text(text)
    print(text + f"written to {out}/mappings.draft.json and .md")
    return 0


def cmd_retrieve(args) -> int:
    from .system import assemble
    s = assemble(_case(args), args.protocol, pathlib.Path(args.workdir))
    g = s.builder.build_graph(s.case)
    plan = s.planner.plan_migration(g, s.case)
    for step in plan.steps:
        if args.step in (None, step.id):
            context = s.retriever.graphrag_retrieve(g, plan.for_step(step, s.case.target_project.revision))
            print(f"{step.id}: {len(context.items)} items, {context.tokens} of {context.budget} tokens")
            for item in context.items:
                print(f"  {'required' if item.required else '        '} {item.kind:12s} {item.id}  [{item.provenance}]")
    return 0


def cmd_graph(args) -> int:
    from .system import assemble
    s = assemble(_case(args), args.protocol, pathlib.Path(args.workdir))
    g = s.builder.build_graph(s.case)
    out = pathlib.Path(args.workdir) / "graph.json"
    g.to_json(out)
    print(json.dumps(g.stats(), indent=1))
    print(f"graph written to {out}")
    return 0


def cmd_plan(args) -> int:
    from .system import assemble
    s = assemble(_case(args), args.protocol, pathlib.Path(args.workdir))
    g = s.builder.build_graph(s.case)
    plan = s.planner.plan_migration(g, s.case)
    for i, st in enumerate(plan.steps, 1):
        print(f"{i:2d} {st.id:36s} {st.mapping_type:16s} {s.case.strategy_for(st.mapping_type):10s} "
              f"after {', '.join(st.depends_on) or '-'}")
    return 0


def run_capture(s, session_file: pathlib.Path, graph) -> list:
    from .knowledge.a12_procedures import EngineeringSession
    spec = json.loads(pathlib.Path(session_file).read_text())
    workdir = pathlib.Path(s.case.workdir) / "sessions" / spec["id"]
    session = EngineeringSession(spec, pathlib.Path(s.case.manifest.paths["firmware"]),
                                 s.case.path("vendor"), workdir)
    return s.procedures.capture_procedures(session, graph, workdir / "actions.jsonl")


def cmd_capture(args) -> int:
    from .system import assemble
    session = _case_file(_case(args), args.session, "procedures", "engineering session")
    s = assemble(_case(args), args.protocol, pathlib.Path(args.workdir))
    g = s.builder.build_graph(s.case)
    procs = run_capture(s, session, g)
    print(to_json(procs))
    return 0


def cmd_migrate(args) -> int:
    from .system import assemble
    s = assemble(_case(args), args.protocol, pathlib.Path(args.workdir), model_config=args.model_config, seed=args.seed, rig_config=args.rig_config,
                 archive_root=_archive_root(_case(args)), replay_run=args.replay_run)
    case = s.prepare()
    g = s.builder.build_graph(case)
    if args.session:
        run_capture(s, pathlib.Path(args.session), g)
    out = s.controller().migrate(case, graph=g, label=args.label)
    print_outcome(out)
    return 0 if out.status == RunOutcome.VERIFIED else 1


def print_outcome(out) -> None:
    print(f"{out.status.value} under {out.protocol_id} ({out.evidence_origin} evidence), "
          f"{out.attempts_used} attempts: {out.reason}")
    for a in out.summary.get("attempts", []):
        print(f"  {a['n']:2d} {a['step']:36s} a{a['attempt']}  {a['result'][:110]}")
    ff = out.summary.get("final_feedback")
    if ff:
        print("  full verification: " + ", ".join(f"{r['stage']} {r['status']}" for r in ff["results"]))
    print(f"  archive: {out.archive}")


def readiness(case_dir: pathlib.Path, protocol: str, workdir: pathlib.Path) -> list:
    """Every input the protocol needs, checked independently."""
    from .stages.prepare.a04_case import CasePreparer
    from .stages.prepare.acquire import artifact_identity
    from .adapters.toolchain import BuildCache, Toolchain
    from .domain.case_checks import load_checks
    rows = []
    spec = CasePreparer.load_spec(case_dir)
    proto = CasePreparer.load_protocol(case_dir, protocol)
    vendor = (case_dir / spec["root"] / spec["vendor"]).resolve()
    checks = load_checks(case_dir, spec)
    cache = BuildCache(workdir, vendor, artifact_identity(case_dir, spec))
    tc = checks.make_toolchain(cache, True) or Toolchain(cache)
    _, problems = CasePreparer().pin_and_hash(case_dir, spec, protocol, tc)
    rows.append(("pinned inputs", "READY" if not problems else "BLOCKED", "; ".join(problems) or
                 "every input present, artifact pins match"))
    ident = tc.identity()
    rows.append(("toolchain", "READY" if all(ident.values()) else "BLOCKED", json.dumps(ident)))
    rows += checks.readiness_rows(proto)
    rows.append(("rig", "READY" if proto["rig"] == "host_model" else "BLOCKED",
                 "host model" if proto["rig"] == "host_model" else
                 "physical bench needs explicit boards, a peer, a stack capture and independent reference traces"))
    if proto.get("require_actual_model"):
        rows.append(("actual model configuration", "BLOCKED", "use --model-config with a pinned real runtime for physical acceptance; recorded patches are rehearsal only"))
    tax = json.loads((case_dir / spec["taxonomy"]).read_text())["types"]
    bad = [t for t, d in tax.items() if d.get("status") not in proto["accepted_taxonomy_status"]]
    need_all = proto.get("require_complete_taxonomy")
    rows.append(("mapping taxonomy (O1)", "BLOCKED" if (need_all and bad) else "READY",
                 f"types not accepted by this protocol: {bad}" if bad else "complete"))
    contract = json.loads((case_dir / spec["contract"]).read_text())
    open_d = [d["id"] for d in contract["expected_deltas"] if d["status"] not in proto["accepted_delta_status"]]
    rows.append(("expected deltas", "OPEN" if open_d else "READY",
                 f"{open_d} not approved; behaviour and conformance will count them as differences"
                 if open_d else "accepted"))
    if "reference_traces" in spec:
        origin = spec["reference_traces"]["origin"]
        rows.append(("replay reference traces (O7)",
                     "READY" if origin in proto["accepted_evidence_origins"] else "BLOCKED",
                     f"traces come from the {origin} probe; this protocol accepts "
                     f"{proto['accepted_evidence_origins']}"))
    else:
        rows.append(("replay reference traces (O7)", "READY", "the case checks no replay"))
    dec = json.loads((case_dir / spec["decisions"]).read_text())["entries"]
    for d in dec:
        if d["status"] == "open":
            rows.append((f"decision {d['id']} ({d['topic']})", "OPEN", d["question"]))
    return rows


def cmd_readiness(args) -> int:
    rows = readiness(_case(args), args.protocol, pathlib.Path(args.workdir))
    width = max(len(r[0]) for r in rows)
    for name, status, detail in rows:
        print(f"{name:{width}s}  {status:8s} {detail}")
    return 0 if all(r[1] == "READY" for r in rows) else 1


def _changes(case_dir: pathlib.Path) -> list:
    return [json.loads(p.read_text()) for p in sorted((case_dir / "changes").glob("*.json"))]


def cmd_predict(args) -> int:
    from .studies.prediction import PredictionStudy
    from .system import assemble
    changes = _changes(_case(args))
    require(changes, f"case {_case(args).name} has no change tasks (changes/*.json)")
    s = assemble(_case(args), "rehearsal", pathlib.Path(args.workdir))
    case = s.prepare()
    g = s.builder.build_graph(case)
    out = s.controller().migrate(case, graph=g, label="for-prediction")
    if out.status != RunOutcome.VERIFIED:
        print("no verified target to change"); return 1
    plan = s.planner.plan_migration(g, case)
    verified = snapshot_of(case, out.revision)
    res = PredictionStudy(s.verifier, plan).evaluate_predictions(
        g, changes, case, verified, pathlib.Path(args.workdir) / "prediction")
    print(json.dumps(res["by_stage"], indent=1))
    return 0


def snapshot_of(case, revision: str):
    from .domain.models import CodeSnapshot
    root = pathlib.Path(case.workdir) / "snapshots" / revision / "firmware"
    rev, files = CodeSnapshot.identity(root, case.manifest.hash, case.target_project.platform)
    return CodeSnapshot(root, rev, case.target_project.platform, files)


def run_transfer(s, graph, platform_file: pathlib.Path):
    from .studies.transfer import TransferStudy

    def migrate(platform, adapted):
        if not platform.get("case"):
            raise Blocked(f"no pinned case for {platform['id']}: its SDK, toolchain, host-model "
                          "binding, rig and acceptance criteria are not in this package")
        from .system import assemble
        path=(pathlib.Path(platform_file).resolve().parent/platform["case"]).resolve()
        fresh=assemble(path,platform.get("protocol","rehearsal"),pathlib.Path(s.case.workdir)/"transfer"/platform["id"])
        require(fresh.case.spec["target"]["platform"]==platform["id"],"transfer platform does not match the pinned case")
        authored={(b["concept"],tuple(b["realization"])) for b in platform.get("bindings",[]) if b.get("reviewed")}
        implemented={(b["concept"],tuple(b["realization"])) for b in fresh.case.data("knowledge")["bindings"] if b["platform"]==platform["id"]}
        require(authored==implemented,"reviewed transfer bindings differ from executable case")
        case=fresh.prepare()
        return fresh.controller().migrate(case,label="transfer")
    return TransferStudy().assess_transfer(graph, platform_file, migrate)


def cmd_transfer(args) -> int:
    from .system import assemble
    platform = _case_file(_case(args), args.platform, "transfer", "transfer platform")
    s = assemble(_case(args), "rehearsal", pathlib.Path(args.workdir))
    g = s.builder.build_graph(s.case)
    print(to_json(run_transfer(s, g, platform).to_dict()))
    return 0


def cmd_evaluate(args) -> int:
    from .studies.method_evaluation import MethodEvaluation
    from .system import assemble
    from .studies.design import load_design
    matrix = args.matrix
    if args.protocol == "pilot" and args.methods is None and matrix is None:
        matrix = "experiments/matrix.yaml"
    design = load_design(pathlib.Path(matrix)) if matrix else None
    if design is not None:
        methods = list(design["pipelines"])
        seeds = design["seeds"]
        if not seeds and not args.seeds:
            raise Blocked("matrix seeds are unassigned. Supply --seeds for an exploratory run")
    else:
        methods = (args.methods or "llm_only,graphrag_spl").split(",")
        seeds = [1]
    if args.seeds:
        try:
            seeds = [int(x) for x in args.seeds.split(",")]
        except ValueError as exc:
            raise Blocked("expected comma-separated integer seeds") from exc
    res = MethodEvaluation(assemble, design=design).evaluate_methods(
        _case(args), args.protocol, methods, seeds,
        pathlib.Path(args.workdir), model_config=args.model_config,
        archive_root=_archive_root(_case(args)))
    print(json.dumps(res["summary"], indent=1))
    print(res["note"])
    return 0


def cmd_experiment(args) -> int:
    from .studies.design import load_design

    print(to_json(load_design(pathlib.Path(args.matrix))))
    return 0


def cmd_instrument(args) -> int:
    """Measurements around the pipeline (plaimera_instruments); reads archives, changes nothing."""
    from plaimera_instruments.report import main as report_main
    try:
        return report_main(args.case, args.run, args.eval, args.out, effort_file=args.effort,
                           labels_file=args.labels, observations_file=args.observations,
                           init_worksheets=args.init_worksheets, init_observations=args.init_observations)
    except (ValueError, KeyError, TypeError, OSError) as exc:
        raise Blocked(f"invalid study evidence: {exc}") from exc


def cmd_stage_map(args) -> int:
    from .registry import stage_map
    text = stage_map()
    if args.write:
        pathlib.Path(args.out).write_text(text)
        print(f"wrote {args.out}")
    else:
        sys.stdout.write(text)
    return 0


def cmd_demo(args) -> int:
    from .studies.prediction import PredictionStudy
    from .system import assemble
    root = pathlib.Path(args.workdir).resolve()
    case_dir = _case(args)
    summary = {"started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    s = assemble(case_dir, "rehearsal", root / "rehearsal", archive_root=_archive_root(case_dir))
    t = time.time()
    case = s.prepare()
    summary["prepare_s"] = round(time.time() - t, 1)
    g = s.builder.build_graph(case)
    summary["graph"] = g.stats()
    procs = [p for session in sorted((case_dir / "procedures").glob("*.json")) for p in run_capture(s, session, g)]
    summary["procedures"] = [{"id": p["id"], "repairs": p["repairs"]} for p in procs]
    t = time.time()
    out = s.controller().migrate(case, graph=g, label="rehearsal")
    summary["migrate_s"] = round(time.time() - t, 1)
    summary["migration"] = {k: v for k, v in out.to_dict().items() if k != "summary"}
    summary["attempts"] = out.summary["attempts"]
    print_outcome(out)
    if (case_dir / "protocol_acceptance.json").is_file():
        summary["readiness_acceptance"] = [list(r) for r in readiness(case_dir, "acceptance", root / "acceptance")]
        try:
            acc = assemble(case_dir, "acceptance", root / "acceptance")
            acc.prepare()
            summary["acceptance"] = "prepared"
        except Blocked as e:
            summary["acceptance"] = f"BLOCKED at A4: {e.reason}"
    else:
        summary["acceptance"] = "the case has no acceptance protocol"
    print(f"acceptance protocol: {summary['acceptance']}")
    changes = _changes(case_dir)
    if out.status == RunOutcome.VERIFIED and changes:
        plan = s.planner.plan_migration(g, case)
        res = PredictionStudy(s.verifier, plan).evaluate_predictions(
            g, changes, case, snapshot_of(case, out.revision), root / "prediction")
        summary["prediction"] = res
        print("prediction study:", json.dumps(res["by_stage"]))
    summary["transfer"] = {}
    for platform in sorted((case_dir / "transfer").glob("*.json")):
        rep = run_transfer(s, g, platform)
        summary["transfer"][platform.stem] = rep.to_dict()
        print(f"transfer {platform.stem}:", json.dumps(rep.mapping_coverage), rep.verification_outcome)
    (root / "SUMMARY.json").write_text(to_json(summary))
    print(f"summary: {root / 'SUMMARY.json'}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="plaimera", description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p, protocol=True):
        p.add_argument("--case", default="cases/legacy/case1_ble_temperature_oled_baseline_v4tov5")
        p.add_argument("--workdir", default="runs/work")
        if protocol:
            p.add_argument("--protocol", default="rehearsal")
        return p

    p = common(sub.add_parser("fetch"), protocol=False)
    p.add_argument("--only", help="one artifact name")
    p.set_defaults(fn=cmd_fetch)
    p = common(sub.add_parser("attach"), protocol=False)
    p.add_argument("--file", required=True)
    p.add_argument("--name", help="declared artifact name, default the file name")
    p.set_defaults(fn=cmd_attach)
    common(sub.add_parser("prepare")).set_defaults(fn=cmd_prepare)
    p = common(sub.add_parser("draft"))
    p.add_argument("--keep", type=int, default=5, help="candidates per legacy function")
    p.add_argument("--compare", action="store_true", help="also report agreement with the reviewed bindings")
    p.set_defaults(fn=cmd_draft)
    p = common(sub.add_parser("retrieve"))
    p.add_argument("--step", help="one step id")
    p.set_defaults(fn=cmd_retrieve)
    common(sub.add_parser("graph")).set_defaults(fn=cmd_graph)
    common(sub.add_parser("plan")).set_defaults(fn=cmd_plan)
    p = common(sub.add_parser("migrate", aliases=["run"]))
    p.add_argument("--label", default="migration")
    p.add_argument("--session", help="capture this engineering session first (A12)")
    p.add_argument("--model-config",help="frozen real-model JSON configuration")
    p.add_argument("--seed",type=int)
    p.add_argument("--rig-config",help="physical bench JSON configuration")
    p.add_argument("--replay-run", type=pathlib.Path, help="archive of live-model responses")
    p.set_defaults(fn=cmd_migrate)
    p = common(sub.add_parser("capture"))
    p.add_argument("--session", help="default: the only session in the case")
    p.set_defaults(fn=cmd_capture)
    common(sub.add_parser("readiness")).set_defaults(fn=cmd_readiness)
    common(sub.add_parser("predict"), protocol=False).set_defaults(fn=cmd_predict)
    p = common(sub.add_parser("transfer"), protocol=False)
    p.add_argument("--platform", help="default: the only platform description in the case")
    p.set_defaults(fn=cmd_transfer)
    p = common(sub.add_parser("evaluate"))
    choice = p.add_mutually_exclusive_group()
    choice.add_argument("--methods", help="legacy four-method names, separated by commas")
    choice.add_argument("--matrix", help="LLM only vs Plaimera (default for --protocol pilot)")
    p.add_argument("--seeds", help="comma-separated trial seeds, default 1 for legacy runs")
    p.add_argument("--model-config",help="frozen real-model JSON configuration")
    p.set_defaults(fn=cmd_evaluate)
    common(sub.add_parser("demo"), protocol=False).set_defaults(fn=cmd_demo)
    p = sub.add_parser("experiment")
    p.add_argument("--matrix", default="experiments/matrix.yaml")
    p.set_defaults(fn=cmd_experiment)
    p = sub.add_parser("instrument")
    p.add_argument("--case", default="cases/legacy/case1_ble_temperature_oled_baseline_v4tov5")
    p.add_argument("--run", help="a run archive directory written by migrate, demo or evaluate")
    p.add_argument("--eval", help="method_evaluation.json written by evaluate")
    p.add_argument("--out", help="write <out>.json and <out>.md instead of printing")
    templates = p.add_mutually_exclusive_group()
    templates.add_argument("--init-worksheets", metavar="DIR", help="create blank effort and blind review forms")
    templates.add_argument("--init-observations", metavar="FILE", help="index first model calls for transcription")
    p.add_argument("--effort", help="matched manual and assisted session records")
    p.add_argument("--labels", help="independently reviewed case labels and coupling descriptors")
    p.add_argument("--observations", help="reviewed first-call decisions for --run")
    p.set_defaults(fn=cmd_instrument)
    p = sub.add_parser("stage-map")
    p.add_argument("--write", action="store_true", help="write the file instead of printing")
    p.add_argument("--out", default="assets/stage-map.md")
    p.set_defaults(fn=cmd_stage_map)
    args = ap.parse_args(argv)
    try:
        return args.fn(args)
    except Blocked as e:
        print(f"BLOCKED: {e.reason}", file=sys.stderr)
        return 3
