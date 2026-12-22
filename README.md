# Plaimera

**AI-Assisted Embedded Software Migration with Software Product Lines and GraphRAG**

Plaimera explores how product-line constraints, evidence retrieved from code and documentation, and language-model assistance can support embedded software migration. Builds, tests, and engineer review assess whether required behavior is preserved.

The name combines **PL** (Product Lines), **AI**, **M** (Migration), **E** (Embedded), and **RA** (Retrieval Augmentation, as in retrieval-augmented generation). Pronounced *play-MEER-ah*.

## Implementation and evidence

- **Firmware:** The legacy STM32F407 implementation and the author-written STM32WB55 CPU1 reference both cross-build in fixture and live-sensor configurations. Eight host scenario comparisons matched the original publisher under the documented normalization rules. A complete Plaimera rehearsal using recorded, author-written patches passed the host-model protocol.
- **Live model:** The [Qwen3 pilot](docs/pilots/second_live_qwen3_pilot.md) reported rejected edits. A later [SDK probe](docs/pilots/sdk_anchor_probe.md) reached compilation. The [two-arm pilot](docs/two-arm-pilot.md) compares an LLM with fixed mapping steps (A) against Plaimera (E), which adds GraphRAG, mapping guidance and SPL planning to the same model. Study seeds and confirmatory results remain pending.
- **Hardware:** Physical BLE acceptance, including on-device behavior on the two platforms, remains pending in the repository records.

The [proposal evidence guide](docs/proposal-evidence.md) shows how to collect matched human effort, review API decisions, measure retrieval and coupling, and check a sequence of revisions under the three-file edit policy. The guard protects shared code by construction.

The [PR25 review](docs/pr25_review.md) records the pilot improvements, the initial recorded diagnostic and the remaining thesis evidence.

See the [workbench](docs/workbench.md) and the [dated validation results](docs/06_validation_results.md) for the evidence behind these claims.

## System map

![1](assets/2026-12-2022_44_28-Plaimerastageandmodulemap-Excel.png)
![2](assets/2026-12-2021_55_07-Settings.png)
![3](assets/2026-12-2021_58_10-.png)
![4](assets/2026-09-1407_54_23-Quantum-resistantpairingevaluationforresource-constrainedbluetoothclassic.png)
![5](assets/2026-04-1215_11_50-Settings.png)
![6](assets/2026-04-1215_08_25-Settings.png)

![Plaimera system map: the migration workbench as a layered stack, with tools, boards and the shared BLE peer](docs/architecture/plaimera-system-map.png)

The layered view follows Brendan Gregg's Linux observability map. SPL plans the migration, GraphRAG retrieves evidence, the language model proposes patches, and verification tools check the candidates. Page 2 records the original design choices.

- System map: [PNG](docs/architecture/plaimera-system-map.png) · [draw.io, two pages](docs/architecture/plaimera-system-map.drawio)
- Layer reference and open decisions (draw.io page 2): [PNG](docs/architecture/plaimera-layer-reference.png)

## System overview
![Plaimera full system overview1, refined layout](docs/architecture/plaimera-system-overview.png)
![Plaimera full system overview2, refined layout](docs/architecture/plaimera-system-overview-v2.png)

The overview has two layouts, each with a PNG preview and an editable draw.io source:

- Refined layout (shown above), with directed flows, the STM32WB55's CPU1 and CPU2 as separate boxes, and a legend: [PNG](docs/architecture/plaimera-system-overview-v2.png) · [draw.io](docs/architecture/plaimera-system-overview-v2.drawio)
- First layout: [PNG](docs/architecture/plaimera-system-overview.png) · [draw.io](docs/architecture/plaimera-system-overview.drawio)

The diagrams capture the proposed system design. The [validation report](docs/06_validation_results.md) identifies the models and runtimes used in the recorded trials.

**TEMP-1 case study.** Preserve the TMP125 temperature service, including GATT reads, notifications, and reconnect behavior, while moving from STM32F407 + BlueNRG-MS (ACI over SPI) to STM32WB55 CPU1 (ACI over shared memory/IPCC to a pinned vendor CPU2 stack). See the [case study](docs/01_case_study.md) for the migration scope and Bluetooth version terminology.

**M1 regression checkpoint:** The [original M1 checklist](docs/milestones/m1-ble-notification.md) covers the first Read/Notify and reconnect path. The implementation now covers the full continuous acquisition application, including failures, subscription changes, advertising retries and long uptime. Physical acceptance still requires matching observations on the actual boards.

## Project layout

The four stages are Prepare, Retrieve, Migrate and Evaluate. The first three form the migration pipeline, and Evaluate compares the migration methods in separate studies. See the [stage map](docs/stage-map.md) for the algorithm and module assignments.

The core names no protocol or board. Each case brings its own artifacts, knowledge and checks. See [cases](docs/cases.md) for the layout and for adding one.

Install the two Python packages from the repository root with `python -m pip install -e .`.

| Path | What it contains |
| --- | --- |
| `src/plaimera/` | A1–A15 workbench, pipeline, adapters and CLI |
| `src/plaimera_instruments/` | Read-only analysis of run archives and evaluation tables |
| `cases/ble_temperature/` | BLE SPI-to-IPCC case: artifacts, board source, target seed, checks, bench |
| `cases/modbus_rtu/` | [Modbus RTU case](cases/modbus_rtu/README.md): FreeModbus on FreeRTOS to Zephyr, on the host |
| `experiments/` | [Two-arm design and diagnostic commands](docs/two-arm-pilot.md) |
| `runs/`, `analysis/` | Generated evidence and report entry points |
| `docs/stage-map.md`, `tests/` | Algorithm registry output and architecture, unit and integration tests |

## Migration workbench

Start with the [build and verification guide](docs/04_build_and_verify.md). The [firmware description](docs/01_case_study.md) and [whole-system description](docs/02_plaimera_system.md) list the tasks, complete pseudocode and code entry points. Open the [two-page editable draw.io circuit file](docs/figures/Plaimera_Chapter15_Figures.drawio) for Fig. 15.2 and Fig. 15.3. See [docs/workbench.md](docs/workbench.md) for the evidence boundaries.

See the [commit log](log.md) for updates. Licensed under the [MIT License](LICENSE).

