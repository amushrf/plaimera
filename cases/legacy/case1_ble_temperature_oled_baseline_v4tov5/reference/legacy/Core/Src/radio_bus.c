#include "hci_tl_interface.h"
#include "spi.h"

int32_t BSP_SPI1_Init(void)
{
  /* main() has already called Cube's MX_SPI1_Init(). */
  return HAL_SPI_GetState(&hspi1) == HAL_SPI_STATE_READY ? 0 : -1;
}

int32_t BSP_SPI1_SendRecv(uint8_t *tx, uint8_t *rx, uint16_t size)
{
  return HAL_SPI_TransmitReceive(&hspi1, tx, rx, size, 10U) == HAL_OK ? 0 : -1;
}

int32_t BSP_GetTick(void)
{
  return (int32_t)HAL_GetTick();
}
