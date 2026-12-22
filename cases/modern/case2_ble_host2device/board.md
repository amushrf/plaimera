# Peripheral and GATT server acceptance

Use an STM32WB55 Nucleo and an independent central. Consult [UM2435](https://www.st.com/resource/en/user_manual/um2435-pnucleowb55-mb1355-and-mb1293-stmicroelectronics.pdf), [PM0271](https://www.st.com/resource/en/programming_manual/pm0271-stm32wb-ble-stack-programming-guidelines-stmicroelectronics.pdf) and the [CubeWB BLE examples](https://github.com/STMicroelectronics/STM32CubeWB). Review GAP advertising, GATT registration and subscription events.

The new board advertises and exposes TEMP-1 Read and Notify. Replay an identical signed sample stream. A peer must discover the service, read before subscribing, receive F3 FD for −525, disable notifications, disconnect and reconnect without stale subscription state. Record both directions. Swapping roles changes control flow, so compare peer-visible values and subscription rules instead of identical call sequences. No target solution or passing run is supplied.

## STM32F407G-DISC1 hardware

Use the STM32F407VG Cortex-M4. Check the PCB revision against [UM1472, LEDs and extension connectors](https://www.st.com/resource/en/user_manual/um1472-discovery-kit-for-stm32f407-mcus-stmicroelectronics.pdf). The smoke test uses GPIOD only. In [RM0090](https://www.st.com/resource/en/reference_manual/DM00031020.pdf), look up RCC_AHB1ENR, GPIOx_MODER and GPIOx_BSRR. Enable GPIOD before programming PD12 (green) and PD14 (red). An LED result covers only the in-memory checks.

For production initialization compare [STM32CubeF4](https://github.com/STMicroelectronics/STM32CubeF4) and [CMSIS device headers and startup](https://github.com/STMicroelectronics/cmsis-device-f4). Keep clock, NVIC and GPIO configuration in the board adapter. Check the exact SDK revision in the case lock before citing source lines.
