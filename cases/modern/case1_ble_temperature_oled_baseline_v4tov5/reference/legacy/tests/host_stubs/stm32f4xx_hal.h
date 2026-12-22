#ifndef TEST_STM32F4XX_HAL_H
#define TEST_STM32F4XX_HAL_H

#include <stddef.h>
#include <stdint.h>

typedef enum { HAL_OK = 0x00U, HAL_ERROR = 0x01U } HAL_StatusTypeDef;
typedef struct { int unused; } SPI_HandleTypeDef;
typedef struct { int unused; } GPIO_TypeDef;
typedef enum { GPIO_PIN_RESET = 0U, GPIO_PIN_SET = 1U } GPIO_PinState;

#define GPIO_PIN_12  ((uint16_t)0x1000U)
#define GPIOB        ((GPIO_TypeDef *)0x40020400UL)
#define TEMP_CS_Pin  GPIO_PIN_12
#define TEMP_CS_GPIO_Port GPIOB

extern SPI_HandleTypeDef hspi2;
void HAL_GPIO_WritePin(GPIO_TypeDef *port, uint16_t pin, GPIO_PinState state);
HAL_StatusTypeDef HAL_SPI_TransmitReceive(SPI_HandleTypeDef *spi,
                                          uint8_t *tx, uint8_t *rx,
                                          uint16_t size, uint32_t timeout);

#endif
