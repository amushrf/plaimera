# Case 1 BLE references

Use the [source catalog](STM32_BLE_Sources.json) and [reading guide](STM32_BLE_Retrieval_Guide.md) for discovery. The [original archives](archives/) are for recovery. Keep these shared files outside source and target retrieval. The two STM32Cube ZIPs use Git LFS.

| Case resources | Board references | Selected SDK material |
| --- | --- | --- |
| [Legacy](../legacy/case1_ble_temperature_oled_baseline_v4tov5/resources/) | F407 SVD, UM1472, RM0090, UM1912, UM1865 and PM0237 | UM1730, Discovery SPI and EXTI, expansion board transport, BlueNRG-MS ACI and HCI |
| [Modern](../modern/case1_ble_temperature_oled_baseline_v4tov5/resources/) | WB55 CM4 and CM0+ SVDs, UM2819, RM0434, AN5289, AN5270 and PM0271 | UM2550, IPCC, sequencer, low power, WB5x release notes, SHCI, BLE core and mailbox |

## Reusing the references

Use the PDFs, device descriptions in `svd/` and selected excerpts in `sdk/` for lookup. Filter by board and core. Keep the modern folder out of legacy-only prompts. The SDK excerpts omit complete applications, unrelated drivers and build dependencies. The source-only index still follows the documents declared in each Keil manifest.

Build from the [case pins](../legacy/case1_ble_temperature_oled_baseline_v4tov5/artifacts.yaml) with the existing Plaimera fetch workflow. The archived CubeWB package reports 1.25.0 and its full BLE stack differs from the pinned 1.24.0 binary. Always use the pinned CPU2 digest and matching release notes for this case. Changing case resources changes the case manifest digest. Use a fresh work directory for the next run.

| SDK folder | Source archive | Version or archive commit |
| --- | --- | --- |
| STM32CubeF4 | [CubeF4](archives/STM32CubeF4-master.zip) | FW.F4.1.29.0 |
| X-CUBE-BLE1 | [BLE1](archives/x-cube-ble1-main.zip) | 6acf7ba4d5a783408443ab44e0b604f188e5d103 |
| STM32CubeWB | [CubeWB](archives/STM32CubeWB-master.zip) | FW.WB.1.25.0 |
| STM32_WPAN | [WPAN](archives/stm32-mw-wpan-main.zip) | 924ec39fdbf59d6563cdd69304ef00a9cdf217d0 |

The [F4 SVD archive](archives/stm32f4-svd.zip) contains version 2.0 and the [WB SVD archive](archives/stm32wb_svd.zip) contains version 1.4. The original filenames are preserved. In CubeWB, the identical project notices are shared in `Projects/LICENSE.md` and the matching sequencer and low-power notices in `Utilities/LICENSE.md`.

For future updates, extract outside the checkout, compare the SDK release with the case pins and copy only relevant files with their licenses. Keep target implementations and prebuilt binaries outside retrieval.
