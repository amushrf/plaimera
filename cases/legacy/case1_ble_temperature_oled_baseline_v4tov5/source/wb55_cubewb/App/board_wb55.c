/*
 * board_wb55.c - board.h for the NUCLEO-WB55RG target bench.
 *
 * GPIO goes through the HAL (already enabled in the template). ADC and SPI use
 * the LL drivers so the template's stm32wbxx_hal_conf.h stays untouched. LEDs
 * use the board support package that the template initialises.
 */
#include "main.h"
#include "board_wb55.h"
#include "tmp125.h"
#include "stm32wbxx_nucleo.h"
#include "stm32wbxx_ll_bus.h"
#include "stm32wbxx_ll_spi.h"

#define TEMP_CS_PORT    GPIOA
#define TEMP_CS_PIN     GPIO_PIN_4
#define SPI_PINS        (GPIO_PIN_5 | GPIO_PIN_6 | GPIO_PIN_7)

#define SPIN_LIMIT      100000u   /* bounded waits: about 2 ms at 64 MHz */




static void gpio_init(void)
{
  GPIO_InitTypeDef g = {0};

  __HAL_RCC_GPIOA_CLK_ENABLE();
  __HAL_RCC_GPIOC_CLK_ENABLE();

  HAL_GPIO_WritePin(TEMP_CS_PORT, TEMP_CS_PIN, GPIO_PIN_SET);

  g.Mode = GPIO_MODE_OUTPUT_PP;
  g.Pull = GPIO_NOPULL;
  g.Speed = GPIO_SPEED_FREQ_LOW;
  g.Pin = TEMP_CS_PIN;
  HAL_GPIO_Init(GPIOA, &g);

  g.Mode = GPIO_MODE_AF_PP;
  g.Speed = GPIO_SPEED_FREQ_HIGH;
  g.Alternate = GPIO_AF5_SPI1;
  g.Pin = SPI_PINS;
  HAL_GPIO_Init(GPIOA, &g);

  g.Mode = GPIO_MODE_ANALOG;
  g.Alternate = 0;
}

static void spi_init(void)
{
  LL_APB2_GRP1_EnableClock(LL_APB2_GRP1_PERIPH_SPI1);
  LL_SPI_SetBaudRatePrescaler(SPI1, LL_SPI_BAUDRATEPRESCALER_DIV128); /* 500 kHz */
  LL_SPI_SetTransferDirection(SPI1, LL_SPI_FULL_DUPLEX);
  LL_SPI_SetClockPhase(SPI1, LL_SPI_PHASE_1EDGE);
  LL_SPI_SetClockPolarity(SPI1, LL_SPI_POLARITY_LOW);
  LL_SPI_SetTransferBitOrder(SPI1, LL_SPI_MSB_FIRST);
  LL_SPI_SetDataWidth(SPI1, LL_SPI_DATAWIDTH_8BIT);
  LL_SPI_SetNSSMode(SPI1, LL_SPI_NSS_SOFT);
  LL_SPI_SetRxFIFOThreshold(SPI1, LL_SPI_RX_FIFO_TH_QUARTER);
  LL_SPI_SetMode(SPI1, LL_SPI_MODE_MASTER);
  LL_SPI_Enable(SPI1);
}



void board_wb55_init(void)
{
  gpio_init();
  spi_init();
  HAL_Delay(150u);

}



static bool spi_byte(uint8_t tx, uint8_t *rx)
{
  uint32_t n = 0u;
  while (LL_SPI_IsActiveFlag_TXE(SPI1) == 0u) {
    if (++n > SPIN_LIMIT) {
      return false;
    }
  }
  LL_SPI_TransmitData8(SPI1, tx);
  n = 0u;
  while (LL_SPI_IsActiveFlag_RXNE(SPI1) == 0u) {
    if (++n > SPIN_LIMIT) {
      return false;
    }
  }
  *rx = LL_SPI_ReceiveData8(SPI1);
  return true;
}

bool board_temp_read(int16_t *centi)
{
  uint8_t hi = 0u;
  uint8_t lo = 0u;
  HAL_GPIO_WritePin(TEMP_CS_PORT, TEMP_CS_PIN, GPIO_PIN_RESET);
  bool ok = spi_byte(0u, &hi) && spi_byte(0u, &lo);   /* SI low */
  for(uint32_t n=0; LL_SPI_IsActiveFlag_BSY(SPI1); ++n) {if(n>=SPIN_LIMIT){ok=false;break;}}
  HAL_GPIO_WritePin(TEMP_CS_PORT, TEMP_CS_PIN, GPIO_PIN_SET);
  return ok && tmp125_decode(hi, lo, centi);
}











void board_led_fault(bool on)
{
  if (on) {
    BSP_LED_On(LED_RED);
  } else {
    BSP_LED_Off(LED_RED);
  }
}
