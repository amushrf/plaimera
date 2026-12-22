# STM32 BLE migration • retrieval sources

**STM32F407G-DISC1 + X-NUCLEO-IDB05A1 → NUCLEO-WB55RG**  
Drive review and ST source links • 22 December 2026

Start with **UM1865 and AN5289** to trace the transport change from BlueNRG-MS over SPI to the WB55 mailbox over IPCC. For each BLE command, compare **UM1865 with AN5270**. Use **PM0237 and PM0271** to check how the application sequences the calls and handles events.

## 1. Ten core manuals

The order below reflects the migration task. ST’s [WB55RG page](https://www.st.com/en/microcontrollers-microprocessors/stm32wb55rg.html) also recommends AN5270, PM0271, AN5289, AN5155 and AN5185.

A **†** marks a download listed by ST or indexed in its documentation that I could not open directly. Use the adjacent ST page and search by document ID if needed. Drive links open your existing copies. Use the download action in Drive to save them.

### [STM32F407-BLEv4](https://drive.google.com/drive/folders/1qRcRKEO_Q0a9lPjhddjVjoHyulyKrvIP)

| Resource | What to retrieve | Your Drive | Other links |
|---|---|---|---|
| [UM1865](https://www.st.com/resource/en/user_manual/um1865-the-bluenrgms-bluetooth-le-stack-application-command-interface-aci-stmicroelectronics.pdf) | BlueNRG-MS ACI commands, events and status codes. Chapter 5 covers SPI framing, readiness and IRQ. | — | — |
| [PM0237](https://www.st.com/resource/en/programming_manual/pm0237-bluenrg-bluenrgms-stacks-programming-guidelines-stmicroelectronics.pdf) | BlueNRG-MS initialization, GAP roles, GATT services, advertising and callbacks. | — | — |
| [UM1912](https://www.st.com/resource/en/user_manual/um1912-getting-started-with-xnucleoidb05a1-ble-expansion-board-based-on-the-spbtlerf-module-for-stm32-nucleo-stmicroelectronics.pdf) | X-NUCLEO-IDB05A1 connector routing and jumper settings. Compare with the actual Discovery wiring. | [Rev 1](https://drive.google.com/file/d/1JeVxmKZki8BQhORf9bXrf0Xd5FPBiuJL/view?usp=drivesdk) | — |
| [UM1472](https://www.st.com/resource/en/user_manual/um1472-discovery-kit-for-stm32f407-mcus-stmicroelectronics.pdf) | Discovery MB997 connectors, onboard pin sharing, clocks and debug configuration. | [Rev 9](https://drive.google.com/file/d/1ivLG3EhEsZbKyLt4uXhc6ZQ8dalTsFAs/view?usp=drivesdk) | — |
| [RM0090](https://www.st.com/resource/en/reference_manual/DM00031020.pdf) † | RCC, GPIO, SPI, EXTI, DMA, I²C and timers. Select the STM32F407 sections. | [Rev 20](https://drive.google.com/file/d/18gP4RzSU-JQ9TYa4jvUHZ8suac83ZOz1/view?usp=drivesdk) | [ST page](https://www.st.com/en/microcontrollers-microprocessors/stm32f407vg.html) |

### [STM32WB55-BLEv5](https://drive.google.com/drive/folders/1N_Gb9wbFxgCyR2MJ3R1tPQj1jCVMMuA6)

| Resource | What to retrieve | Your Drive | Other links |
|---|---|---|---|
| [AN5289](https://www.st.com/resource/en/application_note/an5289-building-wireless-applications-with-stm32wb-series-microcontrollers-stmicroelectronics.pdf) | CPU1/CPU2 roles, IPCC mailbox, shared memory and sequencer. Start with §§3.2 and 4.2–4.4 in Rev 18. | [Rev 18](https://drive.google.com/file/d/1gZP2-b5-DjEEvEh5MUqqGnLttCTxZGkA/view?usp=drivesdk) | — |
| [AN5270](https://www.st.com/resource/en/application_note/an5270-introduction-to-stm32wb-bluetooth-low-energy-wireless-interface-stmicroelectronics.pdf) † | WB ACI/HCI command parameters, events and stack variants. Compare with UM1865. | — | [Other PDF](https://www.st.com/resource/en/application_note/an5270-stm32wb-bluetooth-low-energy-wireless-interface-stmicroelectronics.pdf) · [ST page](https://www.st.com/en/microcontrollers-microprocessors/stm32wb55rg.html) |
| [PM0271](https://www.st.com/resource/en/programming_manual/pm0271-stm32wb-ble-stack-programming-guidelines-stmicroelectronics.pdf) | WB stack initialization, service creation, callbacks and notifications. Filter out WBA-only sections. | — | — |
| [UM2819](https://www.st.com/resource/en/user_manual/um2819-stm32wb-nucleo64-board-mb1355-stmicroelectronics.pdf) † | NUCLEO-WB55RG board MB1355. Pin routing, solder bridges, LEDs and power. | — | [ST page](https://www.st.com/en/evaluation-tools/nucleo-wb55rg.html) |
| [RM0434](https://www.st.com/resource/en/reference_manual/rm0434-stm32wb-series-advanced-armbased-32bit-mcus-stmicroelectronics.pdf) † | WB55 IPCC, HSEM, shared SRAM, RCC, interrupts and I²C registers. | — | [Other PDF](https://www.st.com/resource/en/reference_manual/rm0434-multiprotocol-wireless-32bit-mcu-armbased-cortexm4-with-fpu-bluetooth-lowenergy-and-802154-radio-solution-stmicroelectronics.pdf) · [ST page](https://www.st.com/en/microcontrollers-microprocessors/stm32wb55rg.html) |

## 2. Files already in Drive

- **F407** — Keep UM1472 Rev 9 and UM1912 Rev 1 in the top folder. The [nested board collection](https://drive.google.com/drive/folders/1Opv9JPYLgLgHhEwxoYu3eiyqUv77QPpY) contains [UM1472 Rev 7](https://drive.google.com/file/d/1LtJbNtI96s71P_bXMiuo3EGXzTCMg457/view?usp=drivesdk) and [RM0090 Rev 19](https://drive.google.com/file/d/19XrdxlFaSWwuFH3q77PhNYEVOGX7ctmP/view?usp=drivesdk). The separate Rev 20 copy above is newer than Rev 19. Record the selected revision and index one copy. For DS8626, the linked ST copy is Rev 12 and the Drive copy is Rev 9.
- **WB55** — The target folder was empty when checked. AN5289 Rev 18 is elsewhere in Drive. Reuse it and add AN5270, PM0271, UM2819 and RM0434. Exclude [UM2823](https://drive.google.com/file/d/1sHlQDVoCYEO40wecXJMqVdsnitQo-KO0/view?usp=drivesdk), which covers WB15CC/MB1641. [ST’s board table](https://www.st.com/resource/en/data_brief/nucleo-wb55rg.pdf#page=2) identifies WB55RG as MB1355.
- **Background only** — [AN3364](https://drive.google.com/file/d/1HbP0n5EFGG1QGhsWrCRQnFaC2nOE0HuM/view?usp=drivesdk) is a general STM32 migration guide from 2012. It predates the WB55 and cannot establish the target BLE interface.

## 3. Datasheets, HAL manuals, errata and deployment

| Resource | What to retrieve | Your Drive | Other links |
|---|---|---|---|
| [DS8626](https://www.st.com/resource/en/datasheet/stm32f407vg.pdf) | F407VG package pins, alternate functions and electrical limits. | [Rev 9](https://drive.google.com/file/d/1aeURVdlzy5jTaHSerUCssoLFm-ycEztt/view?usp=drivesdk) | — |
| [UM1725](https://www.st.com/resource/en/user_manual/dm00105879-description-of-stm32f4-haland-ll-drivers-stmicroelectronics.pdf) † | F4 HAL and LL calls for SPI, GPIO interrupts, I²C and DMA. | [Copy](https://drive.google.com/file/d/124K6HQiEE5u6QlAYGxJYFBNT66-TIA4o/view?usp=drivesdk) | [ST page](https://www.st.com/en/embedded-software/stm32cubef4.html) |
| [ES0182](https://www.st.com/resource/en/errata_sheet/es0182-stm32f405407xx-and-stm32f415417xx-device-errata-stmicroelectronics.pdf) | Check peripheral limitations against the F407 silicon revision. | — | — |
| [DS11929](https://www.st.com/resource/en/datasheet/stm32wb55rg.pdf) | WB55RG package pins, alternate functions, memory and electrical limits. | — | — |
| [UM2442](https://www.st.com/resource/en/user_manual/dm00524025-description-of-stm32wb-hal-and-lowlayer-drivers-stmicroelectronics.pdf) † | WB HAL and LL driver calls for IPCC, HSEM, GPIO, I²C and clocks. | — | [ST page](https://www.st.com/en/embedded-software/stm32cubewb.html) |
| [ES0394](https://www.st.com/resource/en/errata_sheet/es0394-stm32wb55xxstm32wb35cx-device-errata-stmicroelectronics.pdf) | Check silicon limitations before attributing behavior to the port. | — | — |
| [AN5185](https://www.st.com/resource/en/application_note/an5185-how-to-use-stmicroelectronics-firmware-upgrade-services-for-stm32wb-mcus-stmicroelectronics.pdf) | Firmware Upgrade Service and CPU2 maintenance. Consult matching release notes before flashing. | — | — |
| [UM2550](https://www.st.com/resource/en/user_manual/dm00597487-getting-started-with-stm32cubewb-for-stm32wb-series-stmicroelectronics.pdf) | CubeWB package layout and coprocessor binary overview. Treat example versions as historical. | — | — |
| [AN5155](https://www.st.com/resource/en/application_note/an5155-stm32cube-mcu-package-examples-for-the-stm32wb-series-stmicroelectronics.pdf) | ST example catalog. Locate comparable applications for engineering checks. | — | — |

## 4. Firmware packages and machine-readable register maps

The package links open ST download pages. The two SVD links point to ZIP archives. Match each device before importing register data.

| Resource | What to retrieve | Your Drive | Other links |
|---|---|---|---|
| [STM32CubeF4](https://www.st.com/en/embedded-software/stm32cubef4.html) | Collect CMSIS definitions, HAL drivers and startup code from the release used to build the legacy firmware. | — | [GitHub](https://github.com/STMicroelectronics/STM32CubeF4) |
| [X-CUBE-BLE1](https://www.st.com/en/embedded-software/x-cube-ble1.html) | BlueNRG-MS drivers and middleware. Match the legacy release and board port. | — | [GitHub](https://github.com/STMicroelectronics/X-CUBE-BLE1) |
| [F4_SVD](https://www.st.com/resource/en/svd/stm32f4-svd.zip?download=true) † | Extract the F407 register definitions for peripheral names, fields and addresses. | — | [ST page](https://www.st.com/en/microcontrollers-microprocessors/stm32f407vg.html) |
| [STM32CubeWB](https://www.st.com/en/embedded-software/stm32cubewb.html) | Retain the CPU2 release notes, middleware headers and stack interface documentation. | — | [GitHub](https://github.com/STMicroelectronics/STM32CubeWB) |
| [WB_stack](https://wiki.st.com/stm32mcu/wiki/Connectivity%3ASTM32WB_BLE_Wireless_Stack) | Check BLE stack variants, GAP roles and GATT capabilities. | — | — |
| [WB_SVD](https://www.st.com/resource/en/svd/stm32wb_svd.zip?download=true) † | Extract the WB55 device description for IPCC, HSEM and peripheral register fields. | — | [ST page](https://www.st.com/en/microcontrollers-microprocessors/stm32wb55rg.html) |

### Files to select inside each release

- **F407** — Keep the project's actual SPI, IRQ, CS and reset definitions, wiring table, peripheral initialization and BlueNRG-MS host transport. Collect the ACI declaration and event headers from the library that compiled the legacy application. Current X-CUBE-BLE1 examples use a different board combination.
- **WB55** — Search the matching STM32CubeWB package for `STM32WB_BLE_Wireless_Interface.html`, `Release_Notes.html` under `Projects/STM32WB_Copro_Wireless_Binaries/STM32WB5x/`, and the declarations for `SHCI_C2_BLE_Init`, GAP, GATT and event handling. Record the installed CPU2 stack variant and version. Use the [stack compatibility tables](https://wiki.st.com/stm32mcu/wiki/Connectivity%3ASTM32WB_BLE_Wireless_Stack) to confirm role support.
- **Version check** — The PM0271 edition reviewed names STM32CubeWB 1.24.0. One indexed [AN5270 edition](https://www.st.com/resource/en/application_note/an5270-stm32wb-bluetooth-low-energy-wireless-interface-stmicroelectronics.pdf) names 1.24.1. Check the downloaded edition against your actual headers and release notes before treating a signature as valid.

## 5. Board schematics

Read the PCB code and revision on each board. Choose one matching MB997 schematic and one matching MB1355 schematic, plus the expansion schematic. If the revision is missing, use the [Discovery](https://www.st.com/en/evaluation-tools/stm32f4discovery.html) or [Nucleo](https://www.st.com/en/evaluation-tools/nucleo-wb55rg.html) design resources. Record the jumper wires between boards separately.

| Resource | What to retrieve | Your Drive | Other links |
|---|---|---|---|
| [IDB05A1](https://www.st.com/resource/en/schematic_pack/x-nucleo-idb05a1_schematic.pdf) | Trace SPI, IRQ, chip select and reset to the expansion connector. | — | — |
| [MB997_B01](https://www.st.com/resource/en/schematic_pack/mb997-f407vgt6-b01-schematic.pdf) | MB997 board revision B01 only. | — | — |
| [MB997_B02](https://www.st.com/resource/en/schematic_pack/mb997-f407vgt6-b02_schematic.pdf) | MB997 board revision B02 only. | [Copy](https://drive.google.com/file/d/1D96_iOoCNJK0Q2MF0H5uGVibKByJ_Xne/view?usp=drivesdk) | — |
| [MB997_C01](https://www.st.com/resource/en/schematic_pack/mb997-f407vgt6-c01_schematic.pdf) | MB997 board revision C01 only. | [Copy](https://drive.google.com/file/d/1lSOiUPLU_bl_aPO8Fn51zFvc2H7n3U3B/view?usp=drivesdk) | — |
| [MB997_D01](https://www.st.com/resource/en/schematic_pack/mb997-f407vgt6-d01_schematic.pdf) | MB997 board revision D01 only. | [Copy](https://drive.google.com/file/d/1EXRkSTQGWHKS36DWaGD0ReIuMgUE-UEk/view?usp=drivesdk) | — |
| [MB997_E01](https://www.st.com/resource/en/schematic_pack/mb997-f407vgt6-e01_schematic.pdf) | MB997 board revision E01 only. | [Copy](https://drive.google.com/file/d/1qHNxmj0mtBtelQDSF6hhB0hxAMiYY-sH/view?usp=drivesdk) | — |
| [MB997_G01](https://www.st.com/resource/en/schematic_pack/mb997-f407vgt6-g01-schematic.pdf) | MB997 board revision G01 only. | — | — |
| [MB1355_C02](https://www.st.com/resource/en/schematic_pack/mb1355-wb55rg-c02_schematic.pdf) | MB1355 board revision C02 only. | — | — |
| [MB1355_D01](https://www.st.com/resource/en/schematic_pack/mb1355-wb55rg-d01_schematic.pdf) † | MB1355 board revision D01 only. | — | [ST page](https://www.st.com/en/evaluation-tools/nucleo-wb55rg.html) |

## 6. Retrieval checks for Plaimera

| Test question | Expected sources |
|---|---|
| Who signals that a legacy event is ready, and how is it read? | UM1865 §5, UM1912 and the actual F407 interrupt handler |
| How does CPU1 initialize BLE and receive CPU2 events? | AN5289, RM0434 and the matching CubeWB transport headers |
| Can the migrated service support reads, subscriptions and notifications after reconnect? | Both ACI references, both programming manuals and the selected stack feature table. Verify behavior separately on hardware. |
| Can the original sensor and OLED share an I²C peripheral on the new pins? | Both board schematics, datasheet alternate-function tables and the actual wiring |

Store the board, document ID, revision, page, section and SDK version with each passage. Preserve complete command tables, including argument types, return codes and associated events. Parse SVD files as structured data. Keep completed target solutions, benchmark answers and test captures outside the generation index. Retain binary images separately for deployment.

This index contains links. No files were moved or changed in Drive.

