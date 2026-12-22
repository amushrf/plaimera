/* STM32F407 system initialization (Cube-generated project support). */
#include "stm32f4xx.h"

uint32_t SystemCoreClock = 16000000U;

const uint8_t AHBPrescTable[16] = {
  0, 0, 0, 0, 0, 0, 0, 0, 1, 2, 3, 4, 6, 7, 8, 9
};
const uint8_t APBPrescTable[8] = {0, 0, 0, 0, 1, 2, 3, 4};

void SystemInit(void)
{
#if (__FPU_PRESENT == 1U) && (__FPU_USED == 1U)
  SCB->CPACR |= ((3UL << 10U * 2U) | (3UL << 11U * 2U));
#endif
  /* Reset clock tree to the HSI default used before SystemClock_Config(). */
  RCC->CR |= RCC_CR_HSION;
  RCC->CFGR = 0U;
  RCC->CR &= ~(RCC_CR_HSEON | RCC_CR_CSSON | RCC_CR_PLLON);
  RCC->PLLCFGR = 0x24003010U;
  RCC->CIR = 0U;
}

void SystemCoreClockUpdate(void)
{
  uint32_t source = RCC->CFGR & RCC_CFGR_SWS;
  uint32_t sysclk = 16000000U;
  if (source == RCC_CFGR_SWS_HSE) {
    sysclk = HSE_VALUE;
  } else if (source == RCC_CFGR_SWS_PLL) {
    uint32_t pllcfgr = RCC->PLLCFGR;
    uint32_t input = (pllcfgr & RCC_PLLCFGR_PLLSRC) != 0U ? HSE_VALUE : HSI_VALUE;
    uint32_t m = pllcfgr & RCC_PLLCFGR_PLLM;
    uint32_t n = (pllcfgr & RCC_PLLCFGR_PLLN) >> 6U;
    uint32_t p = (((pllcfgr & RCC_PLLCFGR_PLLP) >> 16U) + 1U) * 2U;
    if (m != 0U && p != 0U) {
      sysclk = (input / m) * n / p;
    }
  }
  SystemCoreClock = sysclk >> AHBPrescTable[(RCC->CFGR & RCC_CFGR_HPRE) >> 4U];
}
