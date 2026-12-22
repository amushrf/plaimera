# BLE central | Temperature client

The legacy endpoint initiates the link and consumes values. Central and peripheral are GAP roles. Client and server are GATT roles. This example pairs central with client by design. It assumes a single peer matching the TEMP-1 service 12345678-1234-5678-1234-56789abcdef0 and characteristic 12345678-1234-5678-1234-56789abcdef1.

Read keil/legacy.c from handle() to legacy_check(). The adapter scans, filters advertisements, initiates a connection, discovers the primary service, characteristic and descriptor 0x2902, and writes 01 00 to the discovered CCCD. Do not infer the CCCD handle by incrementing the value handle. On BlueNRG-MS consult aci_gap_start_general_discovery_proc, aci_gap_create_connection, aci_gatt_disc_all_primary_services and aci_gatt_write_charac_descriptor in the selected SDK. Check procedure completion and status before advancing.

Only pass notifications for the active connection. Ignore malformed lengths, unrelated handles and pre-subscription traffic. After a failed connected procedure request disconnect, wait for link loss and scan again. Do not display the cached sample as fresh after reconnect.

## BlueNRG-MS transport

Connect the X-NUCLEO-IDB05A1 by signal name. [UM1912](https://www.st.com/resource/en/user_manual/um1912-getting-started-with-xnucleoidb05a1-ble-expansion-board-based-on-the-spbtlerf-module-for-stm32-nucleo-stmicroelectronics.pdf) describes shield routing and jumpers. The repository's F407 example uses SPI1 PB3/PB4/PB5 (SCK/MISO/MOSI), PE4 CS, PE2 IRQ and PE5 reset. Verify the physical wiring and jumper selection before use. PB3/PB4 overlap debug functions. Use SWD without trace and check other onboard SPI clients.

Read [PM0237](https://www.st.com/resource/en/programming_manual/pm0237-bluenrg-bluenrgms-stacks-programming-guidelines-stmicroelectronics.pdf) on GAP procedures, GATT and asynchronous events. Drain pending HCI events in application context. Separate command acceptance from the later procedure-completion event. Match events to the active connection and clear connection-local state on loss.

## STM32F407G-DISC1 hardware

Use the STM32F407VG Cortex-M4. Check the PCB revision against [UM1472, LEDs and extension connectors](https://www.st.com/resource/en/user_manual/um1472-discovery-kit-for-stm32f407-mcus-stmicroelectronics.pdf). The smoke test uses GPIOD only. In [RM0090](https://www.st.com/resource/en/reference_manual/DM00031020.pdf), look up RCC_AHB1ENR, GPIOx_MODER and GPIOx_BSRR. Enable GPIOD before programming PD12 (green) and PD14 (red). An LED result covers only the in-memory checks.

For production initialization compare [STM32CubeF4](https://github.com/STMicroelectronics/STM32CubeF4) and [CMSIS device headers and startup](https://github.com/STMicroelectronics/cmsis-device-f4). Keep clock, NVIC and GPIO configuration in the board adapter. Check the exact SDK revision in the case lock before citing source lines.
