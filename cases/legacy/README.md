# STM32 legacy examples

| Keil project | Legacy behavior | Target reading |
| --- | --- | --- |
| [Case 1](case1_ble_temperature_oled_baseline_v4tov5/keil/case1.uvprojx) | [TMP125 and BLE publisher](case1_ble_temperature_oled_baseline_v4tov5/board.md) | [WB55 and IPCC](../modern/case1_ble_temperature_oled_baseline_v4tov5/board.md) |
| [Case 2](case2_ble_host2device/keil/case2.uvprojx) | [Central and GATT client](case2_ble_host2device/board.md) | [Peripheral and GATT server](../modern/case2_ble_host2device/board.md) |
| [Case 3](case3_modbus_freertos2zephyr/keil/case3.uvprojx) | [FreeModbus input register](case3_modbus_freertos2zephyr/board.md) | [Zephyr RTU server](../modern/case3_modbus_freertos2zephyr/board.md) |

## Scope and reproduction

Each legacy.c runs a deterministic application check on a host or on the F407. The board wrapper uses only GPIOD. Green means the check returned zero. Red means failure. Inspect check_result in the debugger. These checks simulate stack events and require no external wiring. They exercise neither physical BLE, sensor, OLED, UART nor a scheduler. Keep the existing full case sources for migration trials.

Run `python -m unittest tests.unit.test_legacy_examples -v` after installing Plaimera. Each example.json identifies its input and board notes. Case 1 and 3 additionally declare board.md in case.yaml for GraphBuilder passage indexing. Case 2 is a standalone migration exercise without a complete evaluation protocol. Keep modern notes out of legacy prompts. Board notes are local summaries with upstream links. URLs are not downloaded or treated as pinned vendor evidence.

Run `python scripts/index_legacy.py` to build one source-only graph per case under `runs/legacy-index/`. Inspect Symbol, CALLS and DocSpan entries with line numbers. These graphs include board startup and local references and exclude modern implementations.

## Keil µVision 5 on Windows

Install Arm Compiler 6 and STM32F4xx_DFP in Pack Installer. Open a project above and confirm STM32F407VGTx. Do not add a second startup file. The shared f407.c and f407.sct supply the reset vector and memory layout, without a C runtime. Keep the top 4 KiB of SRAM free for the stack. The standalone startup is unsuitable for an RTOS or interrupt-driven application.

From PowerShell at the repository root run

```powershell
.\scripts\keil_legacy.ps1 -UV4 'C:\Keil_v5\UV4\UV4.exe' -Screenshots
```

The [µVision command line](https://www.keil.com/support/man/docs/uv4/uv4_commandline.asp) rebuilds isolated copies. The optional capture step requires an interactive desktop. Open legacy.c, rebuild in that window and show Build Output before confirming capture. Review each PNG for readability and private details. The timestamped runs directory holds HEX, AXF, logs, optional window captures and checksums. Review warnings, vector placement at 0x08000000 and initial MSP 0x20020000 before any hardware use. The script never flashes hardware. No Keil build or board execution is claimed.
