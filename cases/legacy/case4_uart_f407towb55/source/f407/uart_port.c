/* UART of the STM32F407G-DISC1: USART2, TX on PA2. */
#include "stm32f4xx_hal.h"
#include "uart_port.h"

UART_HandleTypeDef huart2;

static void pins_init(void)
{
  GPIO_InitTypeDef pin = {0};

  __HAL_RCC_GPIOA_CLK_ENABLE();
  __HAL_RCC_USART2_CLK_ENABLE();
  pin.Pin = GPIO_PIN_2;
  pin.Mode = GPIO_MODE_AF_PP;
  pin.Pull = GPIO_NOPULL;
  pin.Speed = GPIO_SPEED_FREQ_HIGH;
  pin.Alternate = GPIO_AF7_USART2;
  HAL_GPIO_Init(GPIOA, &pin);
}

bool uart_port_init(void)
{
  pins_init();
  huart2.Instance = USART2;
  huart2.Init.BaudRate = 115200U;
  huart2.Init.WordLength = UART_WORDLENGTH_8B;
  huart2.Init.StopBits = UART_STOPBITS_1;
  huart2.Init.Parity = UART_PARITY_NONE;
  huart2.Init.Mode = UART_MODE_TX;
  huart2.Init.HwFlowCtl = UART_HWCONTROL_NONE;
  huart2.Init.OverSampling = UART_OVERSAMPLING_16;
  return HAL_UART_Init(&huart2) == HAL_OK;
}

bool uart_port_send(const uint8_t *data, uint16_t size)
{
  return HAL_UART_Transmit(&huart2, data, size, 100U) == HAL_OK;
}
