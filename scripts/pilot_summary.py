#!/usr/bin/env python3
"""Summarize only the trials and exact archives named in one evaluation journal."""
import json
import pathlib
import statistics
import sys

from plaimera.studies.ledger import read_ledger


def fmt(value, nd=0):
    return '-' if value is None else (f'{value:,.{nd}f}' if isinstance(value, (int, float)) else str(value))


def main(evaldir):
    evaldir = pathlib.Path(evaldir).resolve()
    header, rows = read_ledger(evaldir / 'trials.jsonl')
    scheduled = len(header.get('trial_order', rows))
    print(f'{len(rows)}/{scheduled} trial(s) finished; {sum(bool(r["blocked"]) for r in rows)} blocked; '
          f'{scheduled - len(rows)} missing')
    print('Exploratory software evidence; host validation does not establish acceptance on the boards or method superiority.')
    if any(row['method'] == 'llm_only' for row in rows):
        print('llm_only was shown the contract and the files to edit, but no legacy source. '
              'Its gap to graphrag_spl does not measure Plaimera.')
    calls, missing_archives = [], []
    for row in rows:
        if 'patch_rejections' in row and 'compiler_failures' in row:
            failures = (f'patch rejections {row["patch_rejections"]}, compiler failures {row["compiler_failures"]}, '
                        f'unclassified build failures {row.get("unclassified_build_failures", 0)}, '
                        f'stalled attempts {row.get("stalled_attempts", 0)}')
        else:
            failures = f'build gate failures {row["build_failures"]} (legacy classification unknown)'
        print(f'- {row["method"]} seed {row["seed"]}: {row.get("evidence_level", "unspecified")}, '
              f'final check {row["final_check"]}, attempts {row["attempts"]}, accepted patches {fmt(row.get("accepted_patches"))}, '
              f'preverified scopes {fmt(row.get("preverified_scopes", 0))}, {failures}, behaviour failures {row["behavior_failures"]}, '
              f'{fmt(row["runtime_s"])} s; human minutes {fmt(row.get("active_human_minutes"))}')
        if not row['verified']:
            print(f'  reason: {str(row.get("reason"))[:300]}')
        build = row.get('legacy_build')
        if build and build['status'] != 'PASS':
            print(f'  legacy build: {build["status"]} ({build.get("failed_component") or "unspecified component"})')
            print(f'  build record: {(evaldir / build["record"]).resolve()}')
            for label, path in build.get('logs', {}).items():
                print(f'  {label} log: {(evaldir / path).resolve()}')
        reference = row.get('archive')
        if not reference:
            print('  0 migration generation calls; blocked before migration' if row.get('generation_calls') == 0
                  else '  no migration archive (legacy journal); model calls unknown')
            continue
        archive = (evaldir / reference).resolve()
        if not archive.is_dir():
            missing_archives.append(str(archive))
            continue
        print(f'  archive: {archive}')
        outcome = archive / 'outcome.json'
        if outcome.is_file():
            attempts = json.loads(outcome.read_text()).get('summary', {}).get('attempts', [])
            failed = next((a for a in attempts if not a['accepted']), None)
            if failed:
                print(f'  first failure: {failed["step"]}: {failed["result"]}')
        for meta in sorted((archive / 'calls').glob('*/metadata.json')):
            data = json.loads(meta.read_text())
            calls.append((row['method'], data))
    for method in sorted({method for method, _ in calls}):
        metadata = [data for m, data in calls if m == method]
        usages = [data.get('usage') or {} for data in metadata]
        timings = [usage.get('timing') or {} for usage in usages]

        def mean(key, values):
            numbers = [v[key] for v in values if v.get(key) is not None]
            return statistics.fmean(numbers) if numbers else None

        rates = [u['output_tokens'] / (t['generation_ms'] / 1000) for u, t in zip(usages, timings)
                 if u.get('output_tokens') and t.get('generation_ms')]
        cached = [u.get('cached_prompt_tokens') for u in usages]
        print(f'{method}: {len(usages)} archived calls, mean prompt {fmt(mean("prompt_tokens", usages))} tokens, '
              f'max prompt {fmt(max((u["prompt_tokens"] for u in usages if u.get("prompt_tokens") is not None), default=None))}, '
              f'mean output {fmt(mean("output_tokens", usages))} tokens, '
              f'mean generation {fmt(mean("generation_ms", timings))} ms, '
              f'output speed {fmt(statistics.fmean(rates) if rates else None, 1)} tokens/s, '
              f'inferred cached tokens {fmt(sum(cached) if all(x is not None for x in cached) else None)}')
        packing = [data['packing'] for data in metadata if isinstance(data.get('packing'), dict)]
        print(f'{method}: packing recorded {len(packing)}/{len(metadata)} calls, '
              f'trimmed calls {sum(bool(p.get("dropped_ids")) for p in packing)}, '
              f'evidence items dropped {sum(len(p.get("dropped_ids", [])) for p in packing)}; '
              'unrecorded calls have unknown trimming')
    for path in missing_archives:
        print('MISSING ARCHIVE: ' + path)
    return 2 if missing_archives else 0


def pilot_exit_status(result, protocol):
    rows = result['rows']
    complete = bool(rows) and not result['missing_trials']
    if protocol in ('model_smoke', 'model_precheck'):
        progress = complete and all(row.get('accepted_patches', 0) > 0 and not row['blocked'] for row in rows)
        return (0 if progress else 2,
                'One-call probe: scoped patch accepted; full migration and independent acceptance NOT assessed.' if progress
                else 'One-call probe: no accepted patch; inspect this failure before a full pilot.')
    ok = complete and all(row['verified'] for row in rows)
    return (0 if ok else 2, 'All scheduled trials HOST_VALIDATED.' if ok
            else 'Pilot finished with blocked or review-required trials; inspect summary.txt.')


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else 'runs/pilot/eval'))
