/* UART of the NUCLEO-WB55RG: USART1, TX on PB6. */
#include "stm32wbxx_hal.h"
#include "uart_port.h"

UART_HandleTypeDef huart1;

static void pins_init(void)
{
  /* MIGRATE[UART_PINS]: switch on the clocks and connect the TX pin to the UART */
}

bool uart_port_init(void)
{
  pins_init();
  /* MIGRATE[UART_SETUP]: configure huart1 and start it */
  return false;
}

bool uart_port_send(const uint8_t *data, uint16_t size)
{
  /* MIGRATE[UART_SEND]: send the bytes */
  (void)data;
  (void)size;
  return false;
}
