# Plaimera

**AI-assisted embedded software migration with software product lines and GraphRAG**

Plaimera explores how to move embedded applications between platforms while preserving their observable behavior. A software product line (SPL) defines constraints, GraphRAG retrieves evidence from code and documentation, and a language model proposes edits. Builds, tests and engineer review determine which changes to keep.

[Evidence](#implementation-and-evidence) · [Cases and setup](#cases-and-setup) · [Run the pilot](#repeating-the-exploratory-ble-pilot) · [Figure guide](#system-map) · [Project layout](#project-layout)

![Source code and engineer input feed the migration workbench, which produces run records and STM32WB55 firmware.](assets/plaimera-system-overview.png)

**Figure 1. From legacy source to target firmware.** The controller brings together retrieved evidence, SPL rules and proposed edits. Verification ties each result to the exact code revision under test. In the BLE case, the application moves to CPU1 while the vendor wireless stack stays on CPU2.

Plaimera (*play-MEER-ah*) combines **PL** (Product Lines), **AI**, **M** (Migration), **E** (Embedded) and **RA** (Retrieval Augmentation).

## Implementation and evidence

| Area | What the repository demonstrates |
| --- | --- |
| Firmware | The STM32F407 implementation and the author-written STM32WB55 CPU1 reference cross-build in both fixture and live-sensor configurations. |
| Host checks | Eight scenario comparisons matched the original publisher under the documented normalization rules. A rehearsal using recorded, author-written patches passed the host-model protocol. |
| Live model | Neither pipeline completed a verified migration in the [archived Qwen3-8B pilot](runs/RESULTS.md). The methods stopped at different steps. The report explains how earlier verifier feedback affected the comparison. |
| Physical BLE | Acceptance on the two boards remains pending. Host checks alone cannot establish over-the-air behavior. |

## Cases and setup

| Case | Migration | Status |
| --- | --- | --- |
| [BLE temperature and OLED](cases/legacy/case1_ble_temperature_oled_baseline_v4tov5/) | STM32F407 with BlueNRG-MS to STM32WB55 | Runnable TEMP-1 case. The [contract](cases/legacy/case1_ble_temperature_oled_baseline_v4tov5/contract.md) covers temperature publishing. OLED support is outside its scope. |
| [BLE central to peripheral](cases/legacy/case2_ble_host2device/) | GATT client to GATT server | Standalone example |
| [Modbus RTU](cases/legacy/case3_modbus_freertos2zephyr/README.md) | FreeModbus on FreeRTOS to Zephyr | Runnable on the host |
| [Text over a serial port](cases/legacy/case4_uart_f407towb55/README.md) | STM32F407 to STM32WB55, UART only | The smallest case: one file, three steps, runnable on the host |

The commands and tests default to `cases/legacy/`. The BLE and Modbus cases also have copies under `cases/modern/`. Use `--case cases/modern/<case>` to select one. Each runnable case uses its directory name as its case ID.

See [STM32 examples and Keil build instructions](cases/legacy/README.md) for the board references and standalone projects.

### Install and test

Use Python 3.12 and run these commands from the repository root.

```sh
python -m pip install -r requirements.lock
python -m pip install -r cases/legacy/case3_modbus_freertos2zephyr/requirements.txt
python -m pip install --no-deps -e .
python -m plaimera stage-map
python -m unittest discover -s tests -t .
```

## Migration workbench

Firmware builds require `make`, a host C compiler and `arm-none-eabi-gcc`. The [validation workflow](.github/workflows/plaimera-validation.yml) lists the compiler dependencies and full rehearsal commands.

```bash
make fetch                        # pinned SDKs and documents for every runnable case
python scripts/fetch_models.py    # embedding model used by retrieval
make firmware                     # both boards, fixture and live variants
make check                        # host model checks and mutants
make test                         # all tests, including the recorded migration
python -m plaimera experiment     # planned two-pipeline design
```

## Repeating the exploratory BLE pilot

The [experiment matrix](experiments/matrix.yaml) compares [LLM-only](experiments/pipeline/a_llm_only.yaml) with fixed mapping steps against [full Plaimera](experiments/pipeline/b_full_plaimera.yaml), which adds GraphRAG, mapping guidance and SPL planning. Both use the same model and limits. Study seeds await approval.

On Linux with an NVIDIA GPU and Ollama, use a fresh output directory for patch contract V5.

```bash
OUT=runs/paired-v5 SEEDS=1 CONTEXT=16384 OUTPUT=4096 bash scripts/pilot_pc.sh
```

### V5 comparison conditions

- **Shared inputs.** Both pipelines receive the public task naming convention, compiler errors and related GCC notes. Static checks describe failures without printing the expected API, header insertion or verification pattern.
- **SPL planning.** Plaimera can restrict an obligation to the SDK file and marker documented in the case knowledge and checked against the SDK catalog. Mapping steps keep their existing editing rules.
- **C edits.** The model can use a displayed marker ID in `old` or supply literal text. The prompt shows the exact source span for each marker, including adjacent stub lines. Citation checks and acceptance criteria still apply.
- **Retries.** Repeating a rejected edit on the same step, accepted revision and verification scope consumes an attempt. The verifier skips recompilation. The next prompt keeps the diagnostic and omits the repeated patch.

Inspect `duplicate_rejection` in attempt metadata, `summary.txt` and `eval/method_evaluation.json`. Report verified migrations separately from compiler invocations saved. Read the [validity note](runs/RESULTS.md#validity-note-added-after-the-v4-audit) before comparing runs.

### Existing study archives

Keep V3 and V4 ledgers unchanged. Rerun the original model before changing the model, tokenizer or retrieval settings. In custom matrices, replace `arms` with `pipelines`, use `[a_llm_only, b_full_plaimera]` and match the case ID in the matrix and [base settings](experiments/base.yaml).

## System map

Start with [Figure 1](#plaimera) for the overall architecture. Choose a section below for a closer look.

| Figures | What to look for |
| --- | --- |
| [2–3 · System architecture](#system-architecture) | Where the workbench runs and how it connects to the boards |
| [4–5 · Migration decisions](#migration-decisions) | When a patch is accepted, retried or sent for review |
| [6–7 · Algorithm reference](#algorithm-reference) | Which module handles each input and output |
| [8–9 · TEMP-1 hardware](#temp-1-hardware) | What changes in the BLE transport and what the peer should observe |
| [10–12 · Retrieval and generation](#retrieval-and-generation) | How code and documentation can guide a patch |
| [13–15 · Research background](#research-background) | How the original proposal differs from the current study |

![1](assets/Diagram_20261227_152758_0000.png)
### System architecture

![Host workbench above the STM32F4 and STM32WB55 boards, with a common BLE peer below both boards.](assets/plaimera-system-map.png)

**Figure 2. Host and device boundaries.** The host prepares inputs, generates patches and runs software checks. The proposed bench uses one BLE peer to observe both boards under the same conditions. Asterisks mark design choices that were open when the diagram was drawn.

![Eight layers from host and device adapters through case preparation, graph retrieval and verification to archived evidence.](assets/Plaimera_Layered_Stack.png)

**Figure 3. Plaimera by layer.** Read from the bottom up to trace a case from its tools and frozen inputs to a migration plan, candidate patch and evaluation record. The side columns list supporting tools and proposed extensions. The [algorithm registry](assets/stage-map.md) tracks the current implementation.

### Migration decisions

![Swimlanes for the researcher, planner, retriever, patch generator, verifier and run archive.](assets/plaimera-process-map.png)

**Figure 4. Who handles each step.** The researcher defines the case contract. The planner orders the work, the retriever supplies evidence and the model proposes edits. A failed check leaves the last accepted revision intact for the next attempt.

![Flowchart branching from scoped checks to retry or acceptance, followed by final checks and a verdict.](assets/2026-12-2021_58_10-.png)

**Figure 5. When a migration stops.** Passing a step makes its candidate the new base. Final checks can reopen an earlier step. A blocked check or exhausted budget sends the run to review. The run protocol determines which checks are required for verification.

### Algorithm reference

![Color-coded table grouping the controller and algorithms A1–A15 by stage and execution order.](assets/2026-12-2022_44_28-Plaimerastageandmodulemap-Excel.png)

**Figure 6. Stages and execution order.** A1 coordinates preparation and repeats retrieval and migration as needed. Evaluation scores the resulting records separately. Read across each row for execution order. The numbers identify modules.

![Table matching each algorithm ID to a Python class or function, its inputs and its outputs.](assets/2026-12-2021_55_07-Settings.png)

**Figure 7. Module inputs and outputs.** Follow a patch through the interfaces. A3 returns context, A7 uses it to produce a candidate snapshot and A2 returns ordered check results. Use the [stage map](assets/stage-map.md) to locate each entry point in the source.

### TEMP-1 hardware

The STM32F407 sends BLE commands over SPI to BlueNRG-MS. On STM32WB55, CPU1 exchanges commands with CPU2 through shared memory and IPCC. The [TEMP-1 contract](cases/legacy/case1_ble_temperature_oled_baseline_v4tov5/contract.md) defines what a client should observe across that change.

![Bluetooth Classic and Low Energy protocol stacks showing host protocols above HCI and controller functions below it.](assets/2026-09-1407_54_23-Quantum-resistantpairingevaluationforresource-constrainedbluetoothclassic.png)

**Figure 8. Where the temperature service fits.** Follow the Low Energy side from GATT and ATT down to the controller and radio. Both boards use BLE. The migration preserves the client’s Read and Notify operations while changing how the application communicates with the wireless stack.

![TMP125 sensor connected over SPI to either board, with the same BLE central receiving temperature values.](assets/temp1-simple-circuit.png)

**Figure 9. A common sensor and peer.** The TMP125 keeps its SPI connection on either board. The application samples once per second and publishes a signed two-byte value in hundredths of a degree Celsius. For example, −5.25 °C appears as `F3 FD` on the wire.

The M1 checkpoint covers the first read, notification and reconnect. The full application also handles sensor failures, subscription changes, advertising retries and long uptime. See the [legacy board notes](cases/legacy/case1_ble_temperature_oled_baseline_v4tov5/board.md) and [target board notes](cases/modern/case1_ble_temperature_oled_baseline_v4tov5/board.md).

### Retrieval and generation

These design illustrations explain the retrieval approach. Some include additional baselines or tools considered during planning. The [current experiment matrix](experiments/matrix.yaml) defines the two pipelines used today.

![Legacy code and traces feed an SPL knowledge graph, patch generation and a test loop for STM32WB55.](assets/image01.png)

**Figure 10. Evidence for a BLE patch.** Legacy code describes the implementation, while reference traces capture the behavior to preserve. The graph connects features to APIs, and test failures guide the next proposed edit.

![Five proposed stages from indexing a source corpus to retrieving evidence, constructing a prompt, generating code and validating firmware.](assets/image03.png)

**Figure 11. From a request to a grounded prompt.** The proposed design indexes source excerpts and their relationships before a migration begins. At query time, retrieval combines relevant excerpts with feature constraints and source identifiers so a reviewer can trace a proposed change.

![Graph retrieval options showing nodes, triples, paths and subgraphs alongside representations for code generation and repair.](assets/image13.png)

**Figure 12. GraphRAG options for coding tasks.** A call path can show why a symbol matters, while an API signature tells the model how to use it. This adaptation of Peng et al. (2024) illustrates ways to supply that context before generation or during repair.

### Research background

<details>
<summary>View the early framework, thesis methodology and related-work comparison (Figures 13–15)</summary>

![Early research sketch connecting hardware coupling, observable behavior, evaluation variants and independent checks.](assets/image05.png)

**Figure 13. Defining the migration boundary.** The sketch separates observable behavior, such as GATT values and event order, from implementation details that may change, such as register addresses. Its A1–A21 numbering and four comparison variants belong to an earlier design.

![Proposal diagram connecting legacy and upgraded application, RTOS, driver and hardware layers through an adaptive middleware layer.](assets/2026-04-1215_11_50-Settings.png)

**Figure 14. Original migration methodology.** The proposal placed API translation and feature selection in adaptive middleware. The current workbench applies SPL constraints when planning edits and checks the resulting firmware against a case contract.

![Related-work table comparing five prior migration approaches and the thesis proposal by target, AI use, strengths and limitations.](assets/2026-04-1215_08_25-Settings.png)

**Figure 15. Research context.** The proposal compares manual feature modeling, timing-aware migration and API recommendation with an AI-assisted SPL approach. The smartwatch in its final row was an early example. The runnable cases here cover STM32 BLE and Modbus RTU.

</details>

## Project layout

| Path | Contents |
| --- | --- |
| [`src/plaimera/`](src/plaimera/) | Controller, A1–A15 algorithms, adapters and command-line interface |
| [`src/plaimera_instruments/`](src/plaimera_instruments/) | Read-only analysis of run archives and evaluation tables |
| [`cases/legacy/`](cases/legacy/) and [`cases/modern/`](cases/modern/) | Case inputs, board references, source code and checks |
| [`experiments/`](experiments/) | Shared settings, pipeline configurations and experiment matrix |
| [`runs/`](runs/) and [`analysis/`](analysis/) | Run evidence and report entry points |
| [`tests/`](tests/) | Architecture, unit and integration tests |
| [`assets/`](assets/) | Figures and the generated algorithm registry |

Regenerate the [stage map](assets/stage-map.md) with `python -m plaimera stage-map --write`.

[Back to top](#plaimera) · [Commit log](log.md) · [MIT License](LICENSE)
