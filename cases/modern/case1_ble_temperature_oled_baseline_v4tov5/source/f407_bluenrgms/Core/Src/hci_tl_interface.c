/**
 ******************************************************************************
 * @file    hci_tl_interface.c
 * @author  SRA Application Team
 * @brief   STM32 BlueNRG HCI Transport Layer interface.
 ******************************************************************************
 * @attention
 *
 * Copyright (c) 2025 STMicroelectronics.
 * All rights reserved.
 *
 * This software is licensed under terms that can be found in the LICENSE file
 * in the root directory of this software component.
 * If no LICENSE file comes with this software, it is provided AS-IS.
 ******************************************************************************
 */

#include "main.h"
#include "hci_tl_interface.h"
#include "hci_tl.h"
#include <stddef.h>

#define HEADER_SIZE       5U
#define MAX_BUFFER_SIZE   255U
#define TIMEOUT_DURATION  15U

EXTI_HandleTypeDef hexti2;

int32_t HCI_TL_SPI_Init(void *pConf)
{
  (void)pConf;
  GPIO_InitTypeDef GPIO_InitStruct = {0};

  __HAL_RCC_GPIOE_CLK_ENABLE();

  GPIO_InitStruct.Pin = HCI_TL_SPI_EXTI_PIN;
  GPIO_InitStruct.Mode = GPIO_MODE_IT_RISING;
  GPIO_InitStruct.Pull = GPIO_NOPULL;
  HAL_GPIO_Init(HCI_TL_SPI_EXTI_PORT, &GPIO_InitStruct);

  GPIO_InitStruct.Pin = HCI_TL_RST_PIN;
  GPIO_InitStruct.Mode = GPIO_MODE_OUTPUT_PP;
  GPIO_InitStruct.Pull = GPIO_NOPULL;
  GPIO_InitStruct.Speed = GPIO_SPEED_FREQ_LOW;
  HAL_GPIO_Init(HCI_TL_RST_PORT, &GPIO_InitStruct);

  GPIO_InitStruct.Pin = HCI_TL_SPI_CS_PIN;
  GPIO_InitStruct.Mode = GPIO_MODE_OUTPUT_PP;
  GPIO_InitStruct.Pull = GPIO_NOPULL;
  GPIO_InitStruct.Speed = GPIO_SPEED_FREQ_LOW;
  HAL_GPIO_Init(HCI_TL_SPI_CS_PORT, &GPIO_InitStruct);

  return BSP_SPI1_Init();
}

int32_t HCI_TL_SPI_DeInit(void)
{
  HAL_GPIO_DeInit(HCI_TL_SPI_EXTI_PORT, HCI_TL_SPI_EXTI_PIN);
  HAL_GPIO_DeInit(HCI_TL_SPI_CS_PORT, HCI_TL_SPI_CS_PIN);
  HAL_GPIO_DeInit(HCI_TL_RST_PORT, HCI_TL_RST_PIN);
  return 0;
}

int32_t HCI_TL_SPI_Reset(void)
{
  HAL_GPIO_WritePin(HCI_TL_SPI_CS_PORT, HCI_TL_SPI_CS_PIN, GPIO_PIN_SET);
  HAL_GPIO_WritePin(HCI_TL_RST_PORT, HCI_TL_RST_PIN, GPIO_PIN_RESET);
  HAL_Delay(5U);
  HAL_GPIO_WritePin(HCI_TL_RST_PORT, HCI_TL_RST_PIN, GPIO_PIN_SET);
  HAL_Delay(5U);
  return 0;
}

int32_t HCI_TL_SPI_Receive(uint8_t *buffer, uint16_t size)
{
  uint16_t byte_count;
  uint8_t len = 0U;
  uint8_t char_ff = 0xffU;
  volatile uint8_t read_char;
  uint8_t header_master[HEADER_SIZE] = {0x0bU, 0U, 0U, 0U, 0U};
  uint8_t header_slave[HEADER_SIZE] = {0U};

  HAL_GPIO_WritePin(HCI_TL_SPI_CS_PORT, HCI_TL_SPI_CS_PIN, GPIO_PIN_RESET);
  if (BSP_SPI1_SendRecv(header_master, header_slave, HEADER_SIZE) == 0 &&
      header_slave[0] == 0x02U) {
    byte_count = (uint16_t)(((uint16_t)header_slave[4] << 8) | header_slave[3]);
    if (byte_count > size) {
      byte_count = size;
    }
    for (len = 0U; len < byte_count; ++len) {
      if (BSP_SPI1_SendRecv(&char_ff, (uint8_t *)&read_char, 1U) != 0) {
        break;
      }
      buffer[len] = read_char;
    }
  }
  HAL_GPIO_WritePin(HCI_TL_SPI_CS_PORT, HCI_TL_SPI_CS_PIN, GPIO_PIN_SET);
  return len;
}

int32_t HCI_TL_SPI_Send(uint8_t *buffer, uint16_t size)
{
  int32_t result;
  uint8_t header_master[HEADER_SIZE] = {0x0aU, 0U, 0U, 0U, 0U};
  uint8_t header_slave[HEADER_SIZE] = {0U};
  static uint8_t read_char_buf[MAX_BUFFER_SIZE];
  uint32_t tickstart = HAL_GetTick();

  do {
    result = 0;
    HAL_GPIO_WritePin(HCI_TL_SPI_CS_PORT, HCI_TL_SPI_CS_PIN, GPIO_PIN_RESET);
    if (BSP_SPI1_SendRecv(header_master, header_slave, HEADER_SIZE) != 0) {
      result = -1;
    } else if (header_slave[0] != 0x02U) {
      result = -1;
    } else if (header_slave[1] < size) {
      result = -2;
    } else if (BSP_SPI1_SendRecv(buffer, read_char_buf, size) != 0) {
      result = -1;
    }
    HAL_GPIO_WritePin(HCI_TL_SPI_CS_PORT, HCI_TL_SPI_CS_PIN, GPIO_PIN_SET);
    if ((HAL_GetTick() - tickstart) > TIMEOUT_DURATION) {
      result = -3;
      break;
    }
  } while (result < 0);

  return result;
}

static int32_t IsDataAvailable(void)
{
  return HAL_GPIO_ReadPin(HCI_TL_SPI_EXTI_PORT, HCI_TL_SPI_EXTI_PIN) == GPIO_PIN_SET;
}

void hci_tl_lowlevel_init(void)
{
  tHciIO fops = {0};

  fops.Init = HCI_TL_SPI_Init;
  fops.DeInit = HCI_TL_SPI_DeInit;
  fops.Send = HCI_TL_SPI_Send;
  fops.Receive = HCI_TL_SPI_Receive;
  fops.Reset = HCI_TL_SPI_Reset;
  fops.GetTick = BSP_GetTick;
  hci_register_io_bus(&fops);

  HAL_EXTI_GetHandle(&hexti2, EXTI_LINE_2);
  HAL_EXTI_RegisterCallback(&hexti2, HAL_EXTI_COMMON_CB_ID,
                            hci_tl_lowlevel_isr);
  HAL_NVIC_SetPriority(EXTI2_IRQn, 1, 0);
  HAL_NVIC_EnableIRQ(EXTI2_IRQn);
}

void hci_tl_lowlevel_isr(void)
{
  while (IsDataAvailable()) {
    if (hci_notify_asynch_evt(NULL) != 0U) {
      return;
    }
  }
}
