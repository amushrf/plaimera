#ifndef HCI_TL_INTERFACE_H
#define HCI_TL_INTERFACE_H

#include "stm32f4xx_hal.h"

#define HCI_TL_SPI_EXTI_PORT GPIOE
#define HCI_TL_SPI_EXTI_PIN  GPIO_PIN_2
#define HCI_TL_SPI_EXTI_IRQn EXTI2_IRQn
#define HCI_TL_SPI_IRQ_PORT  GPIOE
#define HCI_TL_SPI_IRQ_PIN   GPIO_PIN_2
#define HCI_TL_SPI_CS_PORT   GPIOE
#define HCI_TL_SPI_CS_PIN    GPIO_PIN_4
#define HCI_TL_RST_PORT      GPIOE
#define HCI_TL_RST_PIN       GPIO_PIN_5

extern EXTI_HandleTypeDef hexti2;
#define H_EXTI_2 hexti2

int32_t BSP_SPI1_Init(void);
int32_t BSP_SPI1_SendRecv(uint8_t *tx, uint8_t *rx, uint16_t size);
int32_t BSP_GetTick(void);
int32_t HCI_TL_SPI_Init(void *config);
int32_t HCI_TL_SPI_DeInit(void);
int32_t HCI_TL_SPI_Reset(void);
int32_t HCI_TL_SPI_Send(uint8_t *buffer, uint16_t size);
int32_t HCI_TL_SPI_Receive(uint8_t *buffer, uint16_t size);
void hci_tl_lowlevel_init(void);
void hci_tl_lowlevel_isr(void);

#endif /* HCI_TL_INTERFACE_H */
