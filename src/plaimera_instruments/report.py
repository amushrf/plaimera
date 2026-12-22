"""One report from whatever inputs exist: a run archive, an evaluation table, a case.

    python -m plaimera instrument --case cases/legacy/case1_ble_temperature_oled_baseline_v4tov5
    python -m plaimera instrument --run runs/<run> --eval runs/eval/method_evaluation.json

Every section names the research questions it serves. A section whose input is
absent is reported as NOT_RUN with the reason, never left out.
"""
from __future__ import annotations

import json
import math
import pathlib
from typing import Any, Optional

from . import alignment, contrast, effort, incremental, refinement, retrieval, review
from .archive_reader import load_run
from .questions import CASE_RQ4, INSTRUMENT_TO_RQ, RESEARCH_QUESTIONS, check_wording


def _clean(value: Any) -> Any:
    """NaN is not valid JSON; report it as null."""
    if isinstance(value, float) and math.isnan(value):
        return None
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(v) for v in value]
    return value


def build(case_dir: Optional[Any] = None, run_dir: Optional[Any] = None, eval_file: Optional[Any] = None,
          scorer: Any = None, *, effort_file=None, labels_file=None, observations_file=None) -> dict:
    check_wording()
    not_run = lambda reason: {"status": "NOT_RUN", "reason": reason}
    if labels_file and not (case_dir and run_dir):
        raise ValueError("--labels requires a case and run archive")
    if observations_file and not labels_file:
        raise ValueError("--observations requires --labels")
    sections = {
        "effort": not_run("no matched manual and assisted effort log"),
        "decisions": not_run("no reviewed first-call observations"),
        "document_ranking": not_run("no independent document labels"),
        "coupling": not_run("no reviewed coupling descriptors"),
        "incremental": not_run("supply a run archive and its A15 evaluation"),
    }
    if effort_file:
        case_id = review.load(pathlib.Path(case_dir) / "case.yaml")["id"]
        sections["effort"] = effort.summarize(review.load(effort_file), case_id)
    model_origin = protocol_id = None
    if run_dir:
        run = load_run(run_dir)
        protocol_id = run.outcome.get("protocol_id")
        model = json.loads((run.path / "model.json").read_text()) if (run.path / "model.json").is_file() else {}
        model_origin = model.get("kind") or model.get("origin") or "unknown"
        if labels_file:
            labels = review.load(labels_file)
            review.validate(case_dir, labels, run)
            gold = labels["concepts"]
            sections["document_ranking"] = review.document_ranking(run, gold)
            sections["coupling"] = review.coupling(run, gold)
            if observations_file:
                sections["decisions"] = review.semantic_decisions(
                    run, labels_file, gold, review.load(observations_file))
        sections["refinement"] = refinement.summarize(run)
        sections["coexistence"] = refinement.coexistence(run)
        sections["retrieval"] = retrieval.evidence_metrics(run)
        sections["sufficiency"] = retrieval.sufficiency(run)
    else:
        for name in ("refinement", "coexistence", "retrieval", "sufficiency"):
            sections[name] = not_run("no --run archive given")
    if eval_file:
        data = json.loads(pathlib.Path(eval_file).read_text())
        if run_dir:
            sections["incremental"] = incremental.from_evaluation(run, eval_file, data.get("rows", []))
        sections["contrast"] = {**contrast.contrasts(data.get("rows", [])), "study_note": data.get("note")}
    else:
        sections["contrast"] = not_run("no --eval method_evaluation.json given")
    sections["alignment"] = alignment.case_alignment(case_dir, scorer) if case_dir else not_run("no --case given")
    for name, section in sections.items():
        section["serves"] = list(INSTRUMENT_TO_RQ[name][0])
    files = {"effort": effort_file, "labels": labels_file, "observations": observations_file}
    return _clean({"research_questions": RESEARCH_QUESTIONS, "case_rq4": CASE_RQ4,
                   "scope": "Exploratory measurements. Recorded rehearsals and pilot trials do not establish "
                            "live model performance, physical BLE acceptance or a confirmatory study result.",
                   "inputs": {"protocol": protocol_id,
        **{key + "_sha256": review.digest(path) for key, path in files.items() if path},
        "case": str(case_dir) if case_dir else None, "run": str(run_dir) if run_dir else None,
        "eval": str(eval_file) if eval_file else None, "model": model_origin}, "sections": sections})


def _fmt(x: Any) -> str:
    return "n/a" if x is None else (f"{x:.3f}" if isinstance(x, float) else str(x))


def to_markdown(report: dict) -> str:
    s = report["sections"]
    out = ["# Plaimera instrument report", ""]
    out += ["Inputs: " + ", ".join(f"{k}={v}" for k, v in report["inputs"].items() if v) + ".", ""]
    out += [report["scope"], "", "## Research questions (fixed)", ""]
    out += [f"- {k}. {v}" for k, v in report["research_questions"].items()] + [""]
    out += ["**RQ4 for this case study**", "", report["case_rq4"], "",
            "Each build selects one BLE binding. The guard excludes shared files from edits. Runtime switching and physical acceptance are separate.", ""]
    for name, section in s.items():
        out += [f"## {name} (serves {', '.join(section['serves'])})", "", INSTRUMENT_TO_RQ[name][1] + ".", ""]
        if section.get("status") == "NOT_RUN" and not (name == "effort" and section.get("rows")):
            out += [f"Not run: {section['reason']}.", ""]
            continue
        if name == "effort":
            reduction = _fmt(section["reduction_pct"]) + "%" if section["eligible_pairs"] else "not measured"
            out += [f"Matched pairs {section['eligible_pairs']}. Excluded pairs {section['excluded_pairs']}. "
                    f"Reduction in pooled active minutes {reduction}.", "",
                    "| Pair | Manual minutes | Assisted minutes | Human lines saved | Reduction (%) or exclusion |",
                    "|---|---|---|---|---|"]
            for row in section["rows"]:
                times = [_fmt(row["sessions"].get(w, {}).get("active_minutes")) for w in effort.WORKFLOWS]
                out.append(f"| {row['pair']} | {times[0]} | {times[1]} | {_fmt(row.get('human_lines_saved'))} | "
                           f"{row.get('excluded') or _fmt(row.get('reduction_pct'))} |")
            out.append("")
        elif name == "decisions":
            out += [f"First calls for {section['invocations']} of {section['required']} required concepts.", "",
                    "| Unit | TP | FP | FN | Precision | Recall |", "|---|---|---|---|---|---|"]
            for key in ("dependency", "mapping"):
                values = section[key]
                out.append(f"| {key} | {values['tp']} | {values['fp']} | {values['fn']} | "
                           f"{_fmt(values['precision'])} | {_fmt(values['recall'])} |")
            out.append("")
        elif name == "document_ranking":
            out += [f"Ranked {section['queries']} first queries. Unscored {len(section['unscored'])}. "
                    f"Precision@{section['k']} {_fmt(section['precision'])}. "
                    f"Recall@{section['k']} {_fmt(section['recall'])}.", ""]
        elif name == "coupling":
            out += [f"Unattempted concepts {len(section['unattempted'])}. Rows overlap across descriptors.", "",
                    "| Descriptor | Tried | First accepted | Repairs | Host pass | Host fail | Unobserved |",
                    "|---|---|---|---|---|---|---|"]
            for key, group in sorted(section["groups"].items()):
                h = group["first_host"]
                out.append(f"| {key} | {group['attempted']} | {group['first_accepted']} | {group['repairs']} | "
                           f"{h.get('PASS', 0)} | {h.get('FAIL', 0)} | {h.get('UNOBSERVED', 0)} |")
            out.append("")
        elif name == "incremental":
            out += [f"**{section['status']}** for {section['method']} ({section['origin']}).", ""]
            if section.get("reason"):
                out += [section["reason"], ""]
            else:
                out += [f"The audit found {section['intermediate']} distinct intermediate revisions "
                        "that passed scoped build, static and host checks. "
                        f"It excluded {section['accepted_noops']} accepted attempts with no change. "
                        f"The independent check passed for `{section['final']}`.", "",
                        f"The edit guard protects {len(section['common_sha256'])} shared files. "
                        "Matching hashes confirm compliance with the edit policy. "
                        "A recorded run tests a prepared sequence of patches.", ""]
        elif name == "refinement":
            out += [f"Attempts used: {section['attempts_used']}. Steps accepted: {section['steps_accepted']} "
                    f"of {section['steps_planned']} planned.", "",
                    "| Mapping type | Steps | First attempt accepted | Rate | 95% interval | Repairs | Failures by stage |",
                    "|---|---|---|---|---|---|---|"]
            for t, g in section["by_mapping_type"].items():
                stages = ", ".join(f"{k}: {v}" for k, v in g["failures_by_stage"].items()) or "none"
                out.append(f"| {t} | {g['steps']} | {g['first_attempt_accepted']} | {_fmt(g['first_attempt_rate'])} | "
                           f"{_fmt(g['first_attempt_ci95'][0])} to {_fmt(g['first_attempt_ci95'][1])} | {g['repairs']} | {stages} |")
            out.append("")
        elif name == "coexistence":
            out += [f"Scope acceptances {len(section['revisions'])}. Already satisfied scopes {section['preverified_scopes']}. "
                    "These counts alone do not establish an incremental migration.", ""]
        elif name == "retrieval":
            out += [f"Attempts with gold evidence: {section['with_gold']} of {section['attempts']}. "
                    f"Mean recall in the selected context: {_fmt(section['mean_recall_selected'])}. "
                    f"Mean recall in the search seeds: {_fmt(section['mean_recall_seeds'])}. "
                    f"MRR of the seeds: {_fmt(section['mrr_seeds'])}.", ""]
            if section.get("all_mandatory_by_construction"):
                out += ["Mandatory items can inflate selected-context recall. "
                        "Use reviewed document rankings to assess retrieval quality.", ""]
        elif name == "sufficiency":
            out += [f"First attempts accepted: {section['first_attempts_accepted']}, rejected: "
                    f"{section['first_attempts_rejected']}. AUC of retrieval strength: {_fmt(section['auc'])}.", ""]
        elif name == "contrast":
            out += ["| Component | Method | Baseline | Pairs | Only method verified | Only baseline verified | Difference (pp) | Exact p |",
                    "|---|---|---|---|---|---|---|---|"]
            for c in section["contrasts"]:
                out.append(f"| {c['component']} | {c['method']} | {c['baseline']} | {c['pairs']} | "
                           f"{c['verified_only_method']} | {c['verified_only_baseline']} | "
                           f"{_fmt(c['verified_rate_difference_pp'])} | {_fmt(c['mcnemar_exact_p'])} |")
            out += ["", "Differences are method minus baseline in percentage points on matched, nonblocked trials. Exact p-values are exploratory and unadjusted.",
                    "", "| Contrast | Blocked | Unpaired | Cost | Pairs | Mean difference | 95% paired bootstrap interval |",
                    "|---|---|---|---|---|---|---|"]
            for c in section["contrasts"]:
                for field, cost in c["costs"].items():
                    ci = cost["bootstrap_ci95"]
                    bounds = f"{_fmt(ci[0])} to {_fmt(ci[1])}" if ci else "n/a"
                    out.append(f"| {c['method']} minus {c['baseline']} | {c['blocked_pairs']} | "
                               f"{c['unpaired_trials']} | {field} | {cost['pairs']} | "
                               f"{_fmt(cost['mean_difference'])} | {bounds} |")
            out += ["", section["power_note"], ""]
            if section.get("study_note"):
                out += ["Study note: " + section["study_note"], ""]
        elif name == "alignment":
            o = section["overall"]
            out += [f"Scorer: {section['scorer']}. {section['legacy']} to {section['target']}. "
                    f"True target ranked first for {o['top1']} of {o['concepts']} concepts "
                    f"(chance: {_fmt(section['chance_top1_rate'])}). MRR {_fmt(o['mrr'])}.", "",
                    "| Mapping type | Concepts | Ranked first | MRR | Mean margin |", "|---|---|---|---|---|"]
            for t, g in section["by_mapping_type"].items():
                out.append(f"| {t} | {g['concepts']} | {g['top1']} | {_fmt(g['mrr'])} | {_fmt(g['mean_margin'])} |")
            out += ["", "| Concept | Type | Rank of true target | Margin | Nearest target |", "|---|---|---|---|---|"]
            for r in section["rows"]:
                out.append(f"| {r['concept']} | {r['type']} | {r['rank']} | {_fmt(r['margin'])} | {r['nearest']} |")
            out.append("")
    return "\n".join(out)


def main(case_dir, run_dir, eval_file, out, *, init_worksheets=None, init_observations=None, **inputs):
    if init_worksheets:
        labels = review.worksheet(case_dir)
        base = pathlib.Path(init_worksheets)
        base.mkdir(parents=True, exist_ok=False)
        for name, data in (("effort", effort.worksheet(labels["case"])), ("labels", labels),
                           ("documents", review.document_catalog(case_dir))):
            (base / f"{name}.json").write_text(json.dumps(data, indent=2) + "\n")
        print(f"Blank worksheets in {base}. No measurements or approvals recorded.")
        return 0
    if init_observations:
        if not run_dir or not inputs.get("labels_file"):
            raise ValueError("--init-observations requires --run and --labels")
        run = load_run(run_dir)
        labels = inputs["labels_file"]
        review.validate(case_dir, review.load(labels), run)
        sheet = review.observation_sheet(run, labels)
        with pathlib.Path(init_observations).open("x") as handle:
            handle.write(json.dumps(sheet, indent=2) + "\n")
        print(f"First-call worksheet written to {init_observations}")
        return 0
    report = build(case_dir, run_dir, eval_file, **inputs)
    text = to_markdown(report)
    if out:
        base = pathlib.Path(out)
        base.parent.mkdir(parents=True, exist_ok=True)
        base.with_suffix(".json").write_text(json.dumps(report, indent=1) + "\n")
        base.with_suffix(".md").write_text(text + "\n")
        print(f"wrote {base.with_suffix('.json')} and {base.with_suffix('.md')}")
    else:
        print(text)
    return 0
