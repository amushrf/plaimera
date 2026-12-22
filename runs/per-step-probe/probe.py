"""Exploratory probe, not part of the study design or its runner.

Both matrix pipelines attempt every shared BLE mapping step from the same base: the
seed plus the author's recorded patches for all earlier steps. A trial's early stop
therefore cannot hide later steps. Prompts, retrieval, generation, repair feedback and
the five-attempt limit are the project's own; both arms are judged with the same plan
and scope. usage: probe.py --recorded REHEARSAL_ARCHIVE --snapshots DIR --out DIR
                           [--model-config FILE] [--arms a,b]
"""
import argparse, json, pathlib, time
from plaimera.system import assemble
from plaimera.studies.design import load_design, matrix_settings
from plaimera.stages.retrieve.a03_retriever import Retriever
from plaimera.spl.a06_planner import MigrationPlanner
from plaimera.stages.migrate.generate.a07_generator import Generator
from plaimera.artifacts import make_snapshot
from plaimera.domain.models import Blocked

ap = argparse.ArgumentParser()
ap.add_argument('--recorded', type=pathlib.Path, required=True)
ap.add_argument('--snapshots', type=pathlib.Path, required=True)
ap.add_argument('--out', type=pathlib.Path, required=True)
ap.add_argument('--model-config')
ap.add_argument('--arms', default='a_llm_only,b_full_plaimera')
a = ap.parse_args()
CASE = pathlib.Path('cases/legacy/case1_ble_temperature_oled_baseline_v4tov5').resolve()
bases = {}
for t in sorted((a.recorded / 'attempts').glob('*/task.json')):
    d = json.loads(t.read_text()); bases.setdefault(d['step'], d['base_revision'])
design = load_design(pathlib.Path('experiments/matrix.yaml'))
rows = []
a.out.mkdir(parents=True, exist_ok=True)
for arm in a.arms.split(','):
    s = assemble(CASE, 'pilot' if a.model_config else 'rehearsal', a.out / arm, model_config=a.model_config, seed=1,
                 archive_root=a.out / arm / 'runs')
    pilot = json.loads((CASE / 'protocol_pilot.json').read_text())
    cfg = matrix_settings(design, s.case.spec['id'], pilot, [1], 'qwen3:8b')[arm]
    s.retriever = Retriever(None, mode=cfg['retrieval'], embedder=s.retriever.embedder, study=cfg)
    case = s.prepare()
    graph0 = s.builder.build_graph(case)
    judge = MigrationPlanner(spl=True).plan_migration(graph0, case)      # same judge for both arms
    index = s.controller()._index(case)
    for step in [x for x in judge.steps if x.kind == 'mapping']:
        graph = graph0.copy()
        plan = MigrationPlanner(spl=cfg['spl']).plan_migration(graph, case)
        order = [x.id for x in judge.steps]
        earlier = order[:order.index(step.id)]
        for x in plan.steps:
            if x.id in earlier: plan.mark_complete(x)
        own = plan.step(step.id)
        src = a.snapshots / bases[step.id] / 'firmware'
        base = make_snapshot(case.target_project.root, {f: (src / f).read_text() for f in case.permitted_sources()},
                             case.target_project.platform, case.manifest.hash, case.workdir / 'snapshots')
        graph.index_candidate(base, index)
        scope = tuple(earlier) + (step.id,)
        fb = s.verifier.verify(base, case, scope=scope, hardware=False, plan=judge)
        row = {'arm': arm, 'step': step.id, 'type': step.mapping_type, 'base_already_passes': fb.scope_passed, 'attempts': []}
        gen = Generator(case.model, include_strategy=cfg['spl_context'])
        while not fb.scope_passed and not fb.blocked and len(row['attempts']) < 5:
            task = plan.for_step(own, base_revision=base.revision); t0 = time.time(); rec = {'n': task.attempt}
            try:
                ctx = s.retriever.graphrag_retrieve(graph, task, fb)
                cand = gen.llm_migrate(base, ctx, task, fb)
            except Blocked as e:
                row['attempts'].append({**rec, 'blocked': e.reason[:400]}); break
            graph.index_candidate(cand, index)
            fb = s.verifier.verify(cand, case, scope=scope, hardware=False, plan=judge)
            graph.record(cand.revision, fb, scope)
            use = getattr(case.model, 'usage', {}) or {}
            bad = [r for r in fb.results if r.status.value != 'PASS']
            rec.update(accepted=fb.scope_passed, patch_errors=list(cand.patch_errors), evidence=len(ctx.items),
                       failed_stage=bad[0].stage.value if bad else None, diagnostics=list(bad[0].diagnostics)[:4] if bad else [],
                       prompt_tokens=use.get('prompt_tokens'), output_tokens=use.get('output_tokens'),
                       seconds=round(time.time() - t0, 1), edits=gen.last['patch']['edits'])
            (a.out / arm / f"{step.id.replace(':','_')}-a{task.attempt}.prompt.txt").write_text(gen.last['prompt'])
            row['attempts'].append(rec)
        row['passed'] = fb.scope_passed
        rows.append(row)
        (a.out / 'probe.json').write_text(json.dumps(rows, indent=1))
        last = row['attempts'][-1] if row['attempts'] else {}
        print(arm, step.id, 'BASE-OK' if row['base_already_passes'] else 'PASS' if row['passed'] else 'fail', len(row['attempts']),
              last.get('failed_stage') or '', str(last.get('blocked') or last.get('diagnostics') or '')[:200], flush=True)
