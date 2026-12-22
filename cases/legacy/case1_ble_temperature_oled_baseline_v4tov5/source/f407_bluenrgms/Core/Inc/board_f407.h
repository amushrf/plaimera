#ifndef BOARD_F407_H
#define BOARD_F407_H
#include "main.h"
#define TEMP_CS_PORT GPIOB
#define TEMP_CS_PIN GPIO_PIN_12
#define LED_FAULT_PORT GPIOD
#define LED_FAULT_PIN GPIO_PIN_14
extern SPI_HandleTypeDef hspi1,hspi2;
void board_f407_init(void);
#endif
