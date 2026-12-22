# TEMP-1 | Temperature publisher

The sensor in the tracked firmware is TMP125. SPI2 uses PB13/PB14/PB15 and PB12 chip select. Read reference/legacy/Core/Src/tmp125.c for repeated-bit validation, sign extension and quarter-degree conversion. Read reference/legacy/Core/Src/ble_temperature.c for PublishTemperature and aci_gatt_update_char_value. Check Core/Inc/hci_tl_interface.h and Core/Src/stm32f4xx_hal_msp.c under the same reference directory before moving pins.

Sample immediately and every 1000 ms even while disconnected. Encode signed centidegrees little-endian. At −5.25 °C the two bytes are F3 FD. A failed sample preserves the last readable value. A read must work before subscription. Clear subscription state when the link ends. OLED is in the folder name but the existing contract specifies no display driver or wiring. Keep any future rendering outside the radio callback.

## BlueNRG-MS transport

Connect the X-NUCLEO-IDB05A1 by signal name. [UM1912](https://www.st.com/resource/en/user_manual/um1912-getting-started-with-xnucleoidb05a1-ble-expansion-board-based-on-the-spbtlerf-module-for-stm32-nucleo-stmicroelectronics.pdf) describes shield routing and jumpers. The repository's F407 example uses SPI1 PB3/PB4/PB5 (SCK/MISO/MOSI), PE4 CS, PE2 IRQ and PE5 reset. Verify the physical wiring and jumper selection before use. PB3/PB4 overlap debug functions. Use SWD without trace and check other onboard SPI clients.

Read [PM0237](https://www.st.com/resource/en/programming_manual/pm0237-bluenrg-bluenrgms-stacks-programming-guidelines-stmicroelectronics.pdf) on GAP procedures, GATT and asynchronous events. Drain pending HCI events in application context. Separate command acceptance from the later procedure-completion event. Match events to the active connection and clear connection-local state on loss.

## STM32F407G-DISC1 hardware

Use the STM32F407VG Cortex-M4. Check the PCB revision against [UM1472, LEDs and extension connectors](https://www.st.com/resource/en/user_manual/um1472-discovery-kit-for-stm32f407-mcus-stmicroelectronics.pdf). The smoke test uses GPIOD only. In [RM0090](https://www.st.com/resource/en/reference_manual/DM00031020.pdf), look up RCC_AHB1ENR, GPIOx_MODER and GPIOx_BSRR. Enable GPIOD before programming PD12 (green) and PD14 (red). An LED result covers only the in-memory checks.

For production initialization compare [STM32CubeF4](https://github.com/STMicroelectronics/STM32CubeF4) and [CMSIS device headers and startup](https://github.com/STMicroelectronics/cmsis-device-f4). Keep clock, NVIC and GPIO configuration in the board adapter. Check the exact SDK revision in the case lock before citing source lines.
