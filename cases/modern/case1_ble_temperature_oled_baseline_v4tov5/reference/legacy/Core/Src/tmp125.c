#include "tmp125.h"
#include "main.h"
#include "spi.h"
#include <stddef.h>

HAL_StatusTypeDef TMP125_ReadCenti(int16_t *temperature_centi)
{
  uint8_t tx[2] = {0U, 0U};
  uint8_t rx[2] = {0U, 0U};
  if (temperature_centi == NULL) {
    return HAL_ERROR;
  }

  HAL_GPIO_WritePin(TEMP_CS_GPIO_Port, TEMP_CS_Pin, GPIO_PIN_RESET);
  HAL_StatusTypeDef status = HAL_SPI_TransmitReceive(&hspi2, tx, rx, 2U, 10U);
  HAL_GPIO_WritePin(TEMP_CS_GPIO_Port, TEMP_CS_Pin, GPIO_PIN_SET);
  if (status != HAL_OK) {
    return status;
  }

  uint16_t raw = ((uint16_t)rx[0] << 8) | rx[1];
  uint16_t repeated = (raw & 0x20U) ? 0x1FU : 0U;
  /* TMP125 D15 is zero, and D4:D0 repeat D5. */
  if ((raw & 0x8000U) != 0U || (raw & 0x1FU) != repeated) {
    return HAL_ERROR;
  }

  int16_t quarter_degrees = (int16_t)((raw >> 5) & 0x03FFU);
  if ((quarter_degrees & 0x0200) != 0) {
    quarter_degrees = (int16_t)(quarter_degrees - 1024);
  }
  int16_t centi = (int16_t)(quarter_degrees * 25);
  if (centi < -4000 || centi > 12500) {
    return HAL_ERROR;
  }

  *temperature_centi = centi;
  return HAL_OK;
}
