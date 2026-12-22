# Plaimera: local vs GitHub comparison and the migration-method pilot

Date: 2026-12-16

## Local copy vs GitHub

| Item | Finding |
|---|---|
| `main` | Local was **1 commit behind** `origin/main`: #29, "Verify existing scopes and audit live pilot repairs". It touched 23 files (+889/−70): a `model_precheck` protocol, an audit of repeated or stalled patches, new failure-kind counters and 2 new test files. There were no local commits or uncommitted edits, so `main` was fast-forwarded. It now matches GitHub exactly. |
| `fix/*` branches (4) | Each was squash-merged into `main` as PRs #26–#29. They hold no work that isn't on `main`, so they're safe to delete. |
| `pilot/pc-gpu` | 2 commits are not in `main` by patch ID. Their content appears to have been squash-merged as #25. |
| `recovery/full-ble-temperature` (remote only) | It holds 14 commits on an old base (about 1,300 files). It's an earlier history line, not pending work. Left alone. |
| Local-only files | All are ignored: `.venv/`, `vendor/` SDKs, build outputs and 5 pilot run folders under `runs/`. These raw run archives exist only on this machine, so they need a separate backup. |

The 167 unit and integration tests pass on the updated code (2 skipped).

## Running the comparison

The repo already has a harness for this: `scripts/pilot_pc.sh` runs `plaimera evaluate` with paired arms, `llm_only` and `graphrag_spl` (the full Plaimera method). This PC passed its earlier GPU check (RTX 4060, Qwen3-8B Q4, 16k context), and all prerequisites are installed. Started:

```
OUT=runs/pilot-16k-pr29-paired PROTOCOL=pilot METHODS=llm_only,graphrag_spl SEEDS=1 bash scripts/pilot_pc.sh
```

That's a 26-attempt budget per method, written to a new folder. Earlier pairs took about 20 minutes. Results are pending.

**Metrics recorded per trial:** whether the migration was verified, the independent final check, attempts used, patches accepted, patch rejections vs. compiler failures, stalled repeats, behaviour failures, prompt and context tokens, runtime and generation speed. Hands-on human time stays blank until someone measures it.

**Earlier results:** no method has produced a verified migration yet.

| Run | `llm_only` | `graphrag_spl` |
|---|---|---|
| pilot-16k-contract-v2 | 26 attempts, all failed to build; mean prompt 3.8k tokens; 727 s | 26 attempts, all failed to build; mean prompt 7.7k tokens; 445 s |
| pilot-16k-sanitizers | 26 attempts, all failed to build | Blocked after 14 attempts (hit the output-token limit) |
| sdk-anchor-probe (one call) | not run | Compile error: undeclared `APP_BLE_Init` |

**Limits for research claims:**
- One seed at temperature zero can describe what happened but can't show one method is better. `experiments/matrix.yaml` still has `seeds: []` ("awaiting protocol approval").
- The planned five-arm study is wider than this two-arm comparison: plain text RAG, GraphRAG alone, SPL context and the SPL plan.
- `docs/09_pc_pilot.md` suggests a one-attempt `model_precheck` probe on the new code before another full pair. The full pair was run directly because the comparison was requested. The new failure-cause counters will still show what goes wrong.
