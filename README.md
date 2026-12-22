# Plaimera

**AI-Assisted Embedded Software Migration with Software Product Lines and GraphRAG**

Plaimera explores how product-line constraints, evidence retrieved from code and documentation, and language-model assistance can support embedded software migration. Builds, tests, and engineer review assess whether required behavior is preserved.

The name combines **PL** (Product Lines), **AI**, **M** (Migration), **E** (Embedded), and **RA** (Retrieval Augmentation, as in retrieval-augmented generation). Pronounced *play-MEER-ah*.

## Implementation and evidence

The BLE case includes STM32F407 and STM32WB55 firmware, a recorded rehearsal and host comparisons against the original publisher. The [pilot notes](output.md) describe earlier model runs. Physical BLE acceptance and confirmatory study results remain pending.

[STM32 legacy examples, Keil builds and migration references](cases/legacy/README.md)

## Migration workbench

| Case | Directory | Stable case ID |
| --- | --- | --- |
| BLE temperature and OLED | [case1_ble_temperature_oled_baseline_v4tov5](cases/legacy/case1_ble_temperature_oled_baseline_v4tov5/) | `ble_temperature` |
| BLE central to peripheral | [case2_ble_host2device](cases/legacy/case2_ble_host2device/) | Example only |
| Modbus RTU | [case3_modbus_freertos2zephyr](cases/legacy/case3_modbus_freertos2zephyr/) | `modbus_rtu` |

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

## System map

![1](assets/2026-12-2022_44_28-Plaimerastageandmodulemap-Excel.png)
![2](assets/2026-12-2021_55_07-Settings.png)
![3](assets/2026-12-2021_58_10-.png)
![4](assets/2026-09-1407_54_23-Quantum-resistantpairingevaluationforresource-constrainedbluetoothclassic.png)
![5](assets/2026-04-1215_11_50-Settings.png)
![6](assets/2026-04-1215_08_25-Settings.png)

See the [commit log](log.md) for updates. Licensed under the [MIT License](LICENSE).
