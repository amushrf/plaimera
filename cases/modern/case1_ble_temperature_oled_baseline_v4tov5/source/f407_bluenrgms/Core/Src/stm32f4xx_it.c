/*
 * stm32f4xx_it.c - exception and interrupt handlers of the legacy board.
 * Only two interrupts are used: SysTick (HAL time base) and EXTI2 (BlueNRG IRQ
 * line, handled by the X-CUBE-BLE1 transport, which only queues events).
 */
#include "main.h"
#include "hci_tl_interface.h"

void NMI_Handler(void) {}
void HardFault_Handler(void) { for (;;) {} }
void MemManage_Handler(void) { for (;;) {} }
void BusFault_Handler(void) { for (;;) {} }
void UsageFault_Handler(void) { for (;;) {} }
void SVC_Handler(void) {}
void DebugMon_Handler(void) {}
void PendSV_Handler(void) {}

void SysTick_Handler(void)
{
  HAL_IncTick();
}

void EXTI2_IRQHandler(void)
{
  HAL_EXTI_IRQHandler(&hexti2);
}
