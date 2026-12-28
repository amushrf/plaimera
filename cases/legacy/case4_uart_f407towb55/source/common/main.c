/* The same program on both boards: one line per second, on the chip's reset clock. */
#include HAL_HEADER
#include "app.h"
#include "uart_port.h"

void __libc_init_array(void)
{
  /* The start-up file calls this for C++ constructors. There are none. */
}

void SysTick_Handler(void)
{
  HAL_IncTick();
}

int main(void)
{
  HAL_Init();
  (void)uart_port_init();
  for (uint32_t n = 0U;; n++) {
    (void)app_send(app_sample(n));
    HAL_Delay(1000U);
  }
}
