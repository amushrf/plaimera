#ifndef TMP125_H
#define TMP125_H

#include "stm32f4xx_hal.h"

HAL_StatusTypeDef TMP125_ReadCenti(int16_t *temperature_centi);

#endif /* TMP125_H */
