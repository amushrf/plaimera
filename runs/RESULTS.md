# LLM only vs full Plaimera: results of 2026-12-22

Model: Qwen3-8B Q4_K_M (digest 500a1f067a9f), temperature 0, 16,384-token context, 4,096-token output limit, Ollama 0.33.2, RTX 4060 Laptop.
Evidence level: exploratory, host model only. No board was used. Study seeds are still unapproved, so nothing here counts for RQ1 to RQ4.

## Validity note added after the V4 audit

In the archived V4 first prompts, verifier feedback supplied the project-specific task identifier and insertion anchor to Plaimera and named a target API for LLM-only. The identifier appeared only in that feedback in the first Plaimera prompt. The SDK evidence provided the enum location. The two trials stopped on different steps. Their attempt counts cannot establish a same-task advantage. Earlier runs used the same feedback mechanism and may have received similar hints. The table below preserves the original measurements.

From V5, both pipelines receive the project naming convention in the public contract. The SPL method additionally restricts a documented obligation to its reviewed SDK destination. This is part of the treatment. Compiler diagnostics, including GCC notes, remain available to both methods. Keep these runs separate from earlier results and report the shared contract, diagnostic policy and SPL restriction when comparing methods.

## Outcome

No live run produced a verified migration with either method. These runs do not show that Plaimera improves the result with this model.

## End-to-end live runs

| Run | Method | Verified | Accepted / attempts | Stopped at | Prompt tokens | Runtime (s) |
|---|---|---|---|---|---|---|
| BLE, seed 1 | a_llm_only | no | 0 / 5 | MAP:ADD_GATT_SERVICE | 22,685 | 78 |
| BLE, seed 1 | b_full_plaimera | no | 0 / 5 | OBL:ACI_TASK_LIST | 51,423 | 125 |
| BLE, seed 2 | a_llm_only | no | 0 / 5 | MAP:ADD_GATT_SERVICE | 22,633 | 68 |
| BLE, seed 2 | b_full_plaimera | no | 0 / 5 | OBL:ACI_TASK_LIST | 51,401 | 84 |
| BLE, barer baseline | llm_only | no | 0 / 1 | MAP:ADD_GATT_SERVICE, output limit | 3,564 | 138 |
| BLE, barer baseline | graphrag_spl | no | 0 / 5 | OBL:ACI_TASK_LIST | 60,972 | 140 |
| Modbus | llm_only | no | 0 / 16 | MAP:START_SERVER | 24,407 | 158 |
| Modbus | graphrag_spl | no | 0 / 16 | OBL:MODBUS_DEVICETREE | 61,960 | 181 |

Two BLE scopes per trial passed on the supplied seed code before any model call. They are not model achievements.
Seed 2 produced the same distinct patches as seed 1 and is not an independent trial.

## Per-step probe (added for this comparison, not part of the study design)

Each method attempts each shared BLE mapping step from the same base: the seed plus the author's recorded patches for all earlier steps. Up to five attempts per step, same judge for both. Positive control with recorded patches: every step passed.

| Step | a_llm_only | b_full_plaimera |
|---|---|---|
| SEND_COMMAND_AWAIT_COMPLETE, STACK_BRINGUP | already satisfied | already satisfied |
| ADD_GATT_SERVICE | fail | fail |
| ADD_GATT_CHAR | fail | fail; attempt 4 compiled, then blocked in host tests |
| UPDATE_CHAR_VALUE | **pass, attempt 1** | fail |
| ROUTE_STACK_EVENTS | fail | fail |
| DECODE_ATTRIBUTE_MODIFIED | fail | fail |
| START_ADVERTISING | fail | fail |
| APP_TICK | fail | fail |

| Measure | a_llm_only | b_full_plaimera |
|---|---|---|
| Steps passed | 1 of 7 | 0 of 7 |
| Attempts | 31 | 34 |
| Edits that could not be applied | 8 | 19 |
| Build failures after applying | 21 | 12 |
| Static or host-test failures | 1 | 3 |
| Prompt tokens | 142,835 | 396,514 |
| Output tokens | 10,322 | 19,154 |
| Time (s) | 385 | 1,167 |

One differing step cannot separate the methods statistically.

## Recorded rehearsals (author's patches replayed, no model)

BLE and Modbus both verify under graphrag_spl (14 and 9 attempts, final check PASS). llm_only is blocked at attempt 1 because the recorded patches cite evidence ids only Plaimera is given. This checks the pipeline and must not be read as a method comparison.
Demo: change prediction 22 correct, 0 wrong, 20 unobserved. nRF54L15 transfer: 9 of 9 concepts bound, 0 reviewed. Acceptance protocol: blocked, needs a value read from the physical board.

## Limits

- a_llm_only is not a bare LLM: it gets fixed mapping steps, legacy source, the SDK anchor list and verifier feedback. llm_only gets less (no legacy source).
- The matrix disables procedure memory (A12), so b_full_plaimera is the study's definition of full Plaimera.
- Plaimera's evidence includes hand-written binding facts; the leakage audit in to-do.md is still open.
- The probe's starting code contains the author's solutions to earlier steps.
- Timing includes shared-machine noise; the start of the Modbus Plaimera trial overlapped a CPU check.
- human effort, physical BLE behaviour and other models were not measured.

## Evidence

Only this file, `per-step-probe/probe.py` and the two `probe.json` files are in Git. The other folders are local run archives.


- `two-pipeline-pilot-gpu2/` main pair; `live-ble-seed2/`, `live-ble-bare-pair/`, `live-modbus-pair/`, logs in `live-extra/`
- `per-step-probe/live/probe.json`, script `per-step-probe/probe.py`, control in `per-step-probe/control/`
- `recorded-ble-pair/`, `recorded-modbus-pair/`, `demo/SUMMARY.json`
- Not results: `two-pipeline-pilot/`, `two-pipeline-pilot-gpu/` and `per-step-probe/live-aborted-cpu/` (Ollama had not found the GPU)
