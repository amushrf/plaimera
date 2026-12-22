# MODBUS-1 | FreeModbus on FreeRTOS

The full legacy implementation uses a POSIX port. A proposed F407 adapter can use USART2 PA2 TX and PA3 RX (AF7) with a 3.3 V compatible RS-485 transceiver and a separately verified direction GPIO. Check board routing first. Configure 19200 baud, eight data bits, even parity, one stop bit. On STM32F4 account for parity in USART word length. Keep direction asserted until transmission complete (TC), not merely data register empty (TXE). At 11 bits per character and 19200 baud, 3.5 characters take about 2.005 ms.

Read source/legacy/modbus_binding.c for eMBInit, eMBEnable, eMBPoll and eMBRegInputCB. The callback receives address 1 for register 0. Subtract one exactly once. source/common/node_app.c owns sampling. Queue or signal work from the UART/timer adapters to the polling task. Follow the [FreeRTOS kernel](https://github.com/FreeRTOS/FreeRTOS-Kernel) port for the actual compiler and check interrupt priority limits before calling FromISR APIs.

[Modbus application specification §6.4](https://www.modbus.org/docs/Modbus_Application_Protocol_V1_1b3.pdf) defines function 04. For unit 10 request 0A 04 00 00 00 01 30 B1, encode −525 as FD F3, high byte first. RTU CRC order is low byte first. The small example covers one valid read and invalid frame rejection. Use contract.md for exceptions, writes, broadcasts and coils.

## STM32F407G-DISC1 hardware

Use the STM32F407VG Cortex-M4. Check the PCB revision against [UM1472, LEDs and extension connectors](https://www.st.com/resource/en/user_manual/um1472-discovery-kit-for-stm32f407-mcus-stmicroelectronics.pdf). The smoke test uses GPIOD only. In [RM0090](https://www.st.com/resource/en/reference_manual/DM00031020.pdf), look up RCC_AHB1ENR, GPIOx_MODER and GPIOx_BSRR. Enable GPIOD before programming PD12 (green) and PD14 (red). An LED result covers only the in-memory checks.

For production initialization compare [STM32CubeF4](https://github.com/STMicroelectronics/STM32CubeF4) and [CMSIS device headers and startup](https://github.com/STMicroelectronics/cmsis-device-f4). Keep clock, NVIC and GPIO configuration in the board adapter. Check the exact SDK revision in the case lock before citing source lines.
