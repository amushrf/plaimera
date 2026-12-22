# Plaimera

**AI-Assisted Embedded Software Migration with Software Product Lines and GraphRAG**

Plaimera explores how product-line constraints, evidence retrieved from code and documentation, and language-model assistance can support embedded software migration. Builds, tests, and engineer review assess whether required behavior is preserved.

The name combines **PL** (Product Lines), **AI**, **M** (Migration), **E** (Embedded), and **RA** (Retrieval Augmentation, as in retrieval-augmented generation). Pronounced *play-MEER-ah*.

## Implementation and evidence

- **Firmware:** The legacy STM32F407 implementation and the author-written STM32WB55 CPU1 reference both cross-build in fixture and live-sensor configurations. Eight host scenario comparisons matched the original publisher under the documented normalization rules. A complete Plaimera rehearsal using recorded, author-written patches passed the host-model protocol.
- **Live model:** The Qwen3 pilot reported rejected edits. A later SDK probe reached compilation. The [two-pipeline pilot](experiments/matrix.yaml) compares [an LLM with fixed mapping steps](experiments/pipeline/a_llm_only.yaml) (A) against [full Plaimera](experiments/pipeline/b_full_plaimera.yaml) (B), which adds GraphRAG, mapping guidance and SPL planning to the same model. Study seeds and confirmatory results remain pending.
- **Hardware:** Physical BLE acceptance, including on-device behavior on the two platforms, remains pending in the repository records.

The [commit log](log.md) records the pilots in date order.

[STM32 legacy examples, Keil builds and migration references](cases/legacy/README.md)

## Cases and setup

| Case | Directory | Current case ID |
| --- | --- | --- |
| BLE temperature and OLED | [case1_ble_temperature_oled_baseline_v4tov5](cases/legacy/case1_ble_temperature_oled_baseline_v4tov5/) | `case1_ble_temperature_oled_baseline_v4tov5` |
| BLE central to peripheral | [case2_ble_host2device](cases/legacy/case2_ble_host2device/) | Example only |
| Modbus RTU | [case3_modbus_freertos2zephyr](cases/legacy/case3_modbus_freertos2zephyr/) | `case3_modbus_freertos2zephyr` |

Use Python 3.12 and run from the repository root.

```sh
python -m pip install -r requirements.lock
python -m pip install -r cases/legacy/case3_modbus_freertos2zephyr/requirements.txt
python -m pip install --no-deps -e .
python -m plaimera stage-map
python -m unittest discover -s tests -t .
```

The [validation workflow](.github/workflows/plaimera-validation.yml) lists compiler dependencies, artifact downloads and full rehearsal commands. Recorded rehearsals check the workflow. Live model and hardware results require separate evidence.

The [experiment matrix](experiments/matrix.yaml) compares [LLM only](experiments/pipeline/a_llm_only.yaml) and [full Plaimera](experiments/pipeline/b_full_plaimera.yaml). Study seeds are pending.

See the [algorithm registry](assets/stage-map.md) for the prepare, retrieve, migrate and evaluate stages. Regenerate it with `python -m plaimera stage-map --write`.

### Existing study archives

The case IDs now match the directory names. In custom matrices replace `arms` with `pipelines` and use `[a_llm_only, b_full_plaimera]`. Set the same case ID in the matrix and base file. Choose a fresh output directory for new trials and keep earlier ledgers unchanged.

## System map

![Stage and module map: the A1 to A15 modules by stage, in run order](assets/2026-12-2022_44_28-Plaimerastageandmodulemap-Excel.png)
![Module map: class or function, input and output of A1 to A15](assets/2026-12-2021_55_07-Settings.png)
![Migration control flow from case preparation to VERIFIED or REVIEW_REQUIRED](assets/2026-12-2021_58_10-.png)
![Bluetooth system architecture: Classic and Low Energy stacks](assets/2026-09-1407_54_23-Quantum-resistantpairingevaluationforresource-constrainedbluetoothclassic.png)
![Methodology overview from the thesis proposal](assets/2026-04-1215_11_50-Settings.png)
![Comparison of existing research and the proposed framework](assets/2026-04-1215_08_25-Settings.png)

![](assets/Plaimera_Layered_Stack.png)
![](assets/plaimera-process-map.png)
![](assets/temp1-simple-circuit.png)
![](assets/plaimera-system-overview.png)
![](assets/plaimera-system-map.png)
![](assets/image13.png)
![](assets/image01.png)
![](assets/image03.png)
![](assets/image05.png)

**TEMP-1 case study.** Preserve the TMP125 temperature service, including GATT reads, notifications, and reconnect behavior, while moving from STM32F407 + BlueNRG-MS (ACI over SPI) to STM32WB55 CPU1 (ACI over shared memory/IPCC to a pinned vendor CPU2 stack). The [contract](cases/legacy/case1_ble_temperature_oled_baseline_v4tov5/contract.md) states what must stay the same.

**M1 regression checkpoint:** M1 covers the first Read/Notify and reconnect path. The implementation now covers the full continuous acquisition application, including failures, subscription changes, advertising retries and long uptime. Physical acceptance still requires matching observations on the actual boards.

## Project layout

The four stages are Prepare, Retrieve, Migrate and Evaluate. The first three form the migration pipeline, and Evaluate compares the migration methods in separate studies. `python -m plaimera stage-map` prints the algorithm and module assignments.

The core is independent of the protocol and board. Each case brings its own artifacts, knowledge and checks. `cases/legacy/` and `cases/modern/` currently hold the same two runnable cases, with paths set for each folder. The commands, tests and defaults use `cases/legacy/`; pass `--case cases/modern/<case>` for the other copy. `case2_ble_host2device` contains legacy examples rather than a runnable migration case.

Install the two Python packages from the repository root with `python -m pip install -e .`.

| Path | What it contains |
| --- | --- |
| `src/plaimera/` | A1–A15 workbench, pipeline, adapters and CLI |
| `src/plaimera_instruments/` | Read-only analysis of run archives and evaluation tables |
| `cases/legacy/case1_ble_temperature_oled_baseline_v4tov5/` | BLE SPI-to-IPCC case: artifacts, board source, target seed, checks, bench |
| `cases/legacy/case3_modbus_freertos2zephyr/` | [Modbus RTU case](cases/legacy/case3_modbus_freertos2zephyr/README.md): FreeModbus on FreeRTOS to Zephyr, on the host |
| `experiments/` | [Matrix](experiments/matrix.yaml), [shared settings](experiments/base.yaml) and the two setups in `pipeline/`: `a_llm_only` and `b_full_plaimera` |
| `runs/`, `analysis/` | Generated evidence and report entry points |
| `tests/` | Architecture, unit and integration tests |
| `assets/` | Figures shown above |

## Migration workbench

The firmware needs `make`, a host C compiler and `arm-none-eabi-gcc`. Run these commands from the repository root after setup.

```bash
make fetch                        # pinned SDKs and documents of every case
python scripts/fetch_models.py    # embedding model used by retrieval
make firmware                     # both boards, fixture and live variants
make check                        # host model checks and mutants
make test                         # all tests, including the recorded migration
python -m plaimera experiment     # print the planned two-pipeline design
bash scripts/pilot_pc.sh          # live Qwen3-8B pilot, needs an NVIDIA GPU and Ollama
```

The Modbus case has its own [requirements and commands](cases/legacy/case3_modbus_freertos2zephyr/README.md).

See the [commit log](log.md) for updates. Licensed under the [MIT License](LICENSE).

## Repeating the exploratory BLE pilot

Use a fresh output directory for patch contract v5. With the Linux GPU environment, dependencies and Ollama ready, run both methods with the same model and limits.

```bash
OUT=runs/paired-v5 SEEDS=1 CONTEXT=16384 OUTPUT=4096 bash scripts/pilot_pc.sh
```

For C replacements the model can put a displayed marker ID in `old`. The prompt shows the exact accepted source span for that file and step, including adjacent stub lines. Literal replacements remain available. The SDK insertion catalog, citation checks and acceptance criteria still apply.

Identical rejected edits on the same step, accepted revision and verification scope consume an attempt. The verifier rejects the duplicate before compilation. The next prompt keeps the diagnostic and omits the repeated patch. Inspect `duplicate_rejection` in attempt metadata, `summary.txt` and `eval/method_evaluation.json`. Count verified migrations separately from fewer compiler invocations. Keep archived v3 and v4 results separate. Rerun the original model before changing model, tokenizer or retrieval settings.

### V5 comparison conditions

Both pipelines see the same public task naming convention and receive compiler errors and related GCC notes. Static checks describe the failed requirement without printing the expected API, header insertion or verification pattern. The SPL planner can narrow an obligation to an SDK destination marked in the case knowledge and checked against the SDK catalog. This restriction is part of the Plaimera treatment. Mapping steps retain their existing editing rules. See the [validity note](runs/RESULTS.md) before interpreting earlier results.
