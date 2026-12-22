# Zephyr Modbus acceptance

The repository target uses native_sim. For an STM32 port verify the chosen board's UART pinctrl, serial settings and transceiver direction control. Compare the [Zephyr RTU server](https://docs.zephyrproject.org/latest/samples/subsys/modbus/rtu_server/README.html) with the pinned version before adopting its API. Check modbus_init_server and modbus_user_callbacks. Confirm that the first register reaches the callback as address zero. Compare complete RTU replies, including CRC, and silence for a wrong unit, corrupt frame and broadcast write. Run the full block-write contract separately.

## STM32F407G-DISC1 hardware

Use the STM32F407VG Cortex-M4. Check the PCB revision against [UM1472, LEDs and extension connectors](https://www.st.com/resource/en/user_manual/um1472-discovery-kit-for-stm32f407-mcus-stmicroelectronics.pdf). The smoke test uses GPIOD only. In [RM0090](https://www.st.com/resource/en/reference_manual/DM00031020.pdf), look up RCC_AHB1ENR, GPIOx_MODER and GPIOx_BSRR. Enable GPIOD before programming PD12 (green) and PD14 (red). An LED result covers only the in-memory checks.

For production initialization compare [STM32CubeF4](https://github.com/STMicroelectronics/STM32CubeF4) and [CMSIS device headers and startup](https://github.com/STMicroelectronics/cmsis-device-f4). Keep clock, NVIC and GPIO configuration in the board adapter. Check the exact SDK revision in the case lock before citing source lines.
