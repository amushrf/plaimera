# WB55 peripheral acceptance

Read [UM2435](https://www.st.com/resource/en/user_manual/um2435-pnucleowb55-mb1355-and-mb1293-stmicroelectronics.pdf) for the MB1355 Nucleo and [PM0271](https://www.st.com/resource/en/programming_manual/pm0271-stm32wb-ble-stack-programming-guidelines-stmicroelectronics.pdf) for BLE initialization and GATT. Compare [CubeWB](https://github.com/STMicroelectronics/STM32CubeWB) Projects/P-NUCLEO-WB55.Nucleo/Applications/BLE examples with the pinned release. Verify CPU2 wireless binary compatibility before testing.

Observe IPCC event delivery and CPU1 scheduling separately from the application update. Capture reads before subscription, subscribed updates, disabled notifications and a fresh connection. Compare the bytes and sampling cadence against the F407 trace.

## STM32F407G-DISC1 hardware

Use the STM32F407VG Cortex-M4. Check the PCB revision against [UM1472, LEDs and extension connectors](https://www.st.com/resource/en/user_manual/um1472-discovery-kit-for-stm32f407-mcus-stmicroelectronics.pdf). The smoke test uses GPIOD only. In [RM0090](https://www.st.com/resource/en/reference_manual/DM00031020.pdf), look up RCC_AHB1ENR, GPIOx_MODER and GPIOx_BSRR. Enable GPIOD before programming PD12 (green) and PD14 (red). An LED result covers only the in-memory checks.

For production initialization compare [STM32CubeF4](https://github.com/STMicroelectronics/STM32CubeF4) and [CMSIS device headers and startup](https://github.com/STMicroelectronics/cmsis-device-f4). Keep clock, NVIC and GPIO configuration in the board adapter. Check the exact SDK revision in the case lock before citing source lines.
