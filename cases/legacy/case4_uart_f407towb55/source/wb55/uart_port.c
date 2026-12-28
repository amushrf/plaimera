/* UART of the NUCLEO-WB55RG: USART1, TX on PB6. Reference only: no prompt contains it. */
#include "stm32wbxx_hal.h"
#include "uart_port.h"

UART_HandleTypeDef huart1;

static void pins_init(void)
{
  GPIO_InitTypeDef pin = {0};

  __HAL_RCC_GPIOB_CLK_ENABLE();
  __HAL_RCC_USART1_CLK_ENABLE();
  pin.Pin = GPIO_PIN_6;
  pin.Mode = GPIO_MODE_AF_PP;
  pin.Pull = GPIO_NOPULL;
  pin.Speed = GPIO_SPEED_FREQ_HIGH;
  pin.Alternate = GPIO_AF7_USART1;
  HAL_GPIO_Init(GPIOB, &pin);
}

bool uart_port_init(void)
{
  pins_init();
  huart1.Instance = USART1;
  huart1.Init.BaudRate = 115200U;
  huart1.Init.WordLength = UART_WORDLENGTH_8B;
  huart1.Init.StopBits = UART_STOPBITS_1;
  huart1.Init.Parity = UART_PARITY_NONE;
  huart1.Init.Mode = UART_MODE_TX;
  huart1.Init.HwFlowCtl = UART_HWCONTROL_NONE;
  huart1.Init.OverSampling = UART_OVERSAMPLING_16;
  huart1.Init.OneBitSampling = UART_ONE_BIT_SAMPLE_DISABLE;
  huart1.Init.ClockPrescaler = UART_PRESCALER_DIV1;
  huart1.AdvancedInit.AdvFeatureInit = UART_ADVFEATURE_NO_INIT;
  return HAL_UART_Init(&huart1) == HAL_OK;
}

bool uart_port_send(const uint8_t *data, uint16_t size)
{
  return HAL_UART_Transmit(&huart1, data, size, 100U) == HAL_OK;
}
