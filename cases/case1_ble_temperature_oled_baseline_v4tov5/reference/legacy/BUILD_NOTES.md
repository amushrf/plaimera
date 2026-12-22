# Build and hardware validation record

| Item | Status |
| --- | --- |
| MCU target | STM32F407VGT6 / STM32F407G-DISC1 source and linker files present |
| Cube HAL release | Record the exact STM32CubeF4 version selected by CubeMX before build |
| X-CUBE-BLE1 | Requested v6.2.2, commit `d59ea46b0686519151d8d64df5b19233769fef2b`; checkout pending network access |
| Host TMP125 checks | Passed with `make host-test` |
| ARM build | Not run: `arm-none-eabi-gcc` and CubeIDE unavailable |
| BLE radio scan/GATT | Not run: no IDB05A1 hardware connected |
| Sensor warm-response | Not run: no TMP125 breakout connected |
| ST-LINK backup/restore | Not run: no Discovery board connected |

Do not mark the unrun ARM or hardware rows as passed. Append the Cube HAL
version, compiler output, board routing, measured sample cadence, and restore
verification after the first hardware run.
