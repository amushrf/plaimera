/*
 * board_f407.c - board.h for the STM32F407G-DISC1 legacy bench.
 *
 * Owns every peripheral except the BlueNRG transport timing, which stays in
 * the X-CUBE-BLE1 transport files (hci_tl_interface.c, radio_bus.c).
 */
#include "board_f407.h"
#include "board.h"
#include "tmp125.h"

SPI_HandleTypeDef hspi1;
SPI_HandleTypeDef hspi2;


#define DEBOUNCE_MS 30u

static void gpio_init(void)
{
 GPIO_InitTypeDef g={0};
 __HAL_RCC_GPIOB_CLK_ENABLE();__HAL_RCC_GPIOD_CLK_ENABLE();__HAL_RCC_GPIOE_CLK_ENABLE();
 HAL_GPIO_WritePin(TEMP_CS_PORT,TEMP_CS_PIN,GPIO_PIN_SET);
 HAL_GPIO_WritePin(GPIOE,GPIO_PIN_4|GPIO_PIN_5,GPIO_PIN_SET);
 HAL_GPIO_WritePin(LED_FAULT_PORT,LED_FAULT_PIN,GPIO_PIN_RESET);
 g.Mode=GPIO_MODE_OUTPUT_PP;g.Pull=GPIO_NOPULL;g.Speed=GPIO_SPEED_FREQ_LOW;
 g.Pin=TEMP_CS_PIN;HAL_GPIO_Init(GPIOB,&g);
 g.Pin=GPIO_PIN_4|GPIO_PIN_5;HAL_GPIO_Init(GPIOE,&g);
 g.Pin=LED_FAULT_PIN;HAL_GPIO_Init(GPIOD,&g);
 g.Mode=GPIO_MODE_INPUT;g.Pin=GPIO_PIN_2;HAL_GPIO_Init(GPIOE,&g);
}

static void spi_init(SPI_HandleTypeDef *h, SPI_TypeDef *instance,
                     uint32_t prescaler)
{
  h->Instance = instance;
  h->Init.Mode = SPI_MODE_MASTER;
  h->Init.Direction = SPI_DIRECTION_2LINES;
  h->Init.DataSize = SPI_DATASIZE_8BIT;
  h->Init.CLKPolarity = SPI_POLARITY_LOW;
  h->Init.CLKPhase = SPI_PHASE_1EDGE;
  h->Init.NSS = SPI_NSS_SOFT;
  h->Init.BaudRatePrescaler = prescaler;
  h->Init.FirstBit = SPI_FIRSTBIT_MSB;
  h->Init.TIMode = SPI_TIMODE_DISABLE;
  h->Init.CRCCalculation = SPI_CRCCALCULATION_DISABLE;
  h->Init.CRCPolynomial = 7;
  if (HAL_SPI_Init(h) != HAL_OK) {
    Error_Handler();
  }
}



void HAL_SPI_MspInit(SPI_HandleTypeDef *hspi)
{
  GPIO_InitTypeDef g = {0};
  g.Mode = GPIO_MODE_AF_PP;
  g.Pull = GPIO_NOPULL;
  g.Speed = GPIO_SPEED_FREQ_VERY_HIGH;
  if (hspi->Instance == SPI1) {
    __HAL_RCC_SPI1_CLK_ENABLE();
    g.Pin = GPIO_PIN_3 | GPIO_PIN_4 | GPIO_PIN_5;
    g.Alternate = GPIO_AF5_SPI1;
    HAL_GPIO_Init(GPIOB, &g);
  } else if (hspi->Instance == SPI2) {
    __HAL_RCC_SPI2_CLK_ENABLE();
    g.Pin = GPIO_PIN_13 | GPIO_PIN_14 | GPIO_PIN_15;
    g.Alternate = GPIO_AF5_SPI2;
    HAL_GPIO_Init(GPIOB, &g);
  }
}



void board_f407_init(void)
{
  gpio_init();
  spi_init(&hspi1, SPI1, SPI_BAUDRATEPRESCALER_32);    /* BlueNRG: 2.6 MHz */
  spi_init(&hspi2, SPI2, SPI_BAUDRATEPRESCALER_64);    /* TMP125: 656 kHz  */

}

bool board_temp_read(int16_t *centi)
{
  uint8_t tx[2] = {0U, 0U};   /* SI stays low: no shutdown request */
  uint8_t rx[2] = {0U, 0U};
  HAL_GPIO_WritePin(TEMP_CS_PORT, TEMP_CS_PIN, GPIO_PIN_RESET);
  const HAL_StatusTypeDef st = HAL_SPI_TransmitReceive(&hspi2, tx, rx, 2U, 10U);
  HAL_GPIO_WritePin(TEMP_CS_PORT, TEMP_CS_PIN, GPIO_PIN_SET);
  return st == HAL_OK && tmp125_decode(rx[0], rx[1], centi);
}











void board_led_fault(bool on)
{
  HAL_GPIO_WritePin(LED_FAULT_PORT, LED_FAULT_PIN, on ? GPIO_PIN_SET : GPIO_PIN_RESET);
}
