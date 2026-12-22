# Plaimera thesis to-do

The next milestone is a paired BLE migration from STM32F407 + BlueNRG-MS to STM32WB55. The reference firmwares cross-build. The host rehearsal passed with author-written patches, and four Qwen2.5 smoke trials reached their output limit. The Qwen3-8B pilot and physical BLE acceptance are pending. [Validation results](docs/06_validation_results.md)

## Proposal evidence

- [x] Keep the four proposal questions and distinguish the operational RQ4. Can Plaimera migrate the BLE service incrementally without changing the shared application code?
- [x] Add separate human-effort, mapping, retrieval, coupling and shared-source checks. [Evidence guide](docs/proposal-evidence.md)
- [ ] Freeze independently reviewed labels for all nine concepts before inspecting trial outcomes. Keep the dated review separate from prompts.
- [ ] Run the checks on the paired live archives. Keep the reference builds, recorded diagnostics and physical captures separately identifiable.
- [ ] Seek written agreement from Dr. Emad on the narrower RQ4 and the disposition of Objective 3. Document whether adaptive runtime middleware remains required or an explicit scope revision is approved. Record the SDK-only limits of RQ2 and the UART exclusion.

## Before the pilot

- [ ] Confirm the two-semester extension request cites the planned Q1/Q2 paper and has reached Dr. Emad. Send him the reference number.
- [ ] With Dr. Emad, confirm the chapter structure, TEMP-1 and OLED scope and timed RQ1 comparator. Agree what can be submitted if board evidence is pending, and confirm the title and research questions against the approved proposal. [Supervisor decisions](docs/thesis/thesis-outline.md#decisions-for-supervisor-review)
- [ ] Pin the demo firmware revision and identify its sensor and OLED. TEMP-1 specifies TMP125 over SPI. Photograph both setups from above and check the wiring table against the matching drivers and CubeMX `.ioc`, where available. Record which sensor and display behaviours to test. [Case description](docs/01_case_study.md)
- [ ] Save the F407 advertising scan. With the shared Bleak peer, capture service discovery, a read, subscription, two distinct temperature notifications, and a fresh value after reconnecting and resubscribing. Link the trace to the flashed binary hash and source revision. [Peer](cases/ble_temperature/bench/peer.py) · [M1 checklist](docs/milestones/m1-ble-notification.md)
- [ ] Keep a dated log of key ideas and design decisions. Link each decision to the paper, code change, or observation that prompted it.

## Compare the LLM with fixed mapping steps against Plaimera

- [ ] Name the tested Plaimera configuration. Pin the Qwen3-8B weights digest, tokenizer, runtime, task order, toolchain and CPU2 stack. Freeze the context size, output reserve, retry budget, paired seeds and pass criteria. Check that a complete patch fits. [Study settings](experiments/base.yaml) · [Behaviour contract](cases/ble_temperature/contract.md)
- [ ] Audit what each method can see. The common WB55 starting tree replaces `custom_app.c`, `custom_stm.c`, and `integration_edits.json` with seed files. Inventory the supplied drivers and headers. Inspect the actual initial and repair prompts, retrieved material, and hand-written graph facts for reference edits or held-out answers. Resolve any exposure before attributing a difference to the method. [Seed files](cases/ble_temperature/seed/wb55_cubewb/App) · [Case preparation](src/plaimera/stages/prepare/a04_case.py)
- [ ] Verify the pinned MiniLM model and tokenizer for retrieval. Run the same migration once with the LLM following fixed mapping steps and once with the named GraphRAG and SPL configuration. Save each run ID, actual prompt, generated patch, and build log. [Workbench](docs/workbench.md)
- [ ] Before physical acceptance, resolve H1 (the seven-type taxonomy) and H2 (allowed platform differences D1–D4) in the decision record. Collect both ST-LINK serials, measured WB55 secure flash boundary (SFSA), installed CPU2 version, binary hash and provisioning log, and an independent physical ACI reference trace. [Decision record](cases/ble_temperature/decisions.json) · [Bench guide](docs/04_build_and_verify.md)
- [ ] Follow M1 through M1-10. For each buildable candidate, repeat the two-session test on the WB55 with the same peer (M1-08), compare traces (M1-09), and link each verdict to its binary and evidence (M1-10). Record results before and after repairs, failed and untested checks, lines edited, and hands-on minutes. Mark unmeasured time as missing. [M1 checklist](docs/milestones/m1-ble-notification.md)
- [ ] Repeat with the agreed seeds. Report verified runs out of all scheduled trials and show rejected, blocked, and missing runs separately. Record repair time and the first failure point.
- [ ] For RQ1, time comparable manual work prospectively. Prefer another engineer or an unfamiliar matched task where feasible. Record prior familiarity, one-off knowledge authoring, hands-on edits and review, and machine runtime separately. [Thesis outline](docs/thesis/thesis-outline.md)

## Before the paired study

- [ ] Audit initial and repair prompts for both arms. Check that only Plaimera receives retrieved evidence and SPL guidance. Verify the shared edit permissions, diagnostics and independent checks. [Protocol](docs/two-arm-pilot.md)
- [ ] Port the full case and verifier as a versioned study input. The staged case has nine concepts and three obligations. The full TEMP-1 reference has ten concepts and six obligations. Score all six obligations independently of each arm’s plan. [Staged case](cases/ble_temperature/knowledge.json) · [Full case reference](https://github.com/amushrf/plaimera/blob/8333dc963215b73c89ac2be759b77359801411d2/cases/ble_temperature/knowledge.json)
- [ ] Report the difference in host validation between Plaimera and the LLM with fixed mapping steps under the common 26-attempt budget. Report first proposals and repairs separately. Limit conclusions to the combined method. [Study settings](experiments/base.yaml) · [Runner](src/plaimera/studies/method_evaluation.py)
- [ ] Justify the trial count and fill the empty seed list before running the paired study. Identify deterministic repeats at temperature zero when counting independent trials. Run the refinement, retrieval, and sufficiency instruments on real archives. Pair outcomes by task and seed with `contrast` and report discordant pairs, unmatched trials, and per-method intervals where justified. [Matrix](experiments/matrix.yaml) · [Paired analysis](src/plaimera_instruments/contrast.py)

## Beyond one case

- [x] Separate the core from the BLE case, pin artifacts per case, draft mappings and add a Modbus RTU case. [Cases](docs/cases.md)
- [x] Keep Modbus block writes all-or-nothing on Zephyr (M1). [Contract](cases/modbus_rtu/contract.md)
- [ ] Decide the Modbus items M2 to M4: functions 17 and 23, an independent reviewer, and boards. [Decisions](cases/modbus_rtu/decisions.json)
- [ ] Run the Modbus case once with the pinned Qwen3-8B under the exploratory protocol. Report it apart from the paired study.
- [ ] Settle the three use cases with Dr. Emad. The OLED variant and the BLE central gateway of the draft have no case yet.

## Literature and manuscript

- [x] Record the page, platform and scoring rule for the migration pass@1 result in [EmbedAgent](https://doi.org/10.1145/3744916.3787788), and extract the knowledge and repair-loop ideas from [AutoEmbed](https://doi.org/10.1145/3774906.3800466). [Comparison and reproduction plan](docs/thesis/embedagent-autoembed.md)
- [ ] Agree the EmbedBench reproduction scope with Dr. Emad, then replay released replies in Wokwi before running Qwen3-8B. Keep it separate from the paired study. [Reproduction plan](docs/thesis/embedagent-autoembed.md#embedbench-reproduction-plan)
- [ ] Confirm with Dr. Emad that "second" and "fourth" mean AutoEmbed's knowledge generation and auto-programming stages. Decide whether to add usage fields to the bindings before the protocol freeze.
- [ ] Extract design and pipeline ideas from the remaining paper Dr. Emad shared.
- [ ] Draft the TEMP-1 example and contribution in Chapter 1. Finish Chapter 2 §§2.9–2.16 with a comparison of related migration, retrieval, and SPL methods. Update the existing Chapters 3–4 against the pinned implementation and protocol. Describe code size, peripherals, protocols, interrupt and timing dependencies. [Writing order](docs/thesis/thesis-outline.md#writing-order)
- [ ] Prepare Chapter 5’s trial ledger and results tables now. Link each result to its evidence and discuss single-case scope, curated graph facts, the supplied WB55 files, and host versus board tests. Share the first draft with Dr. Emad after adding the pilot results.
- [ ] Obtain an independent review of the RQ2 dependency and API mapping labels. For the M1 verdict, seek a second reviewer where available and record who reviewed each result. [Thesis outline](docs/thesis/thesis-outline.md) · [M1 checklist](docs/milestones/m1-ble-notification.md)
- [ ] Package the pinned code and model settings, prompts, knowledge graph snapshot, run archives, traces, and rerun commands. Agree on public release timing if the package will be published.
- [ ] Send Dr. Emad the journal shortlist. Record JCR quartile, category, and year, with separate columns for editorial, post-review, and final decision times where reported. Choose the venue after evaluation and writing, with *Journal of Systems and Software* first and *Journal of Systems Architecture* second.

[19 November supervision record](https://github.com/amushrf/scratchNov26/blob/main/Thesis/plaimera-supervision-record-2026-11-19/plaimera-supervision-record-2026-11-19-consolidated.md)
