#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>

#include "tmp125.h"

SPI_HandleTypeDef hspi2;
static uint8_t frame[2];
static HAL_StatusTypeDef transfer_status;
static GPIO_PinState cs_state = GPIO_PIN_SET;
static unsigned transfer_count;
static unsigned cs_assertions;
static unsigned cs_releases;

void HAL_GPIO_WritePin(GPIO_TypeDef *port, uint16_t pin, GPIO_PinState state)
{
  (void)port;
  (void)pin;
  cs_state = state;
  if (state == GPIO_PIN_RESET) {
    ++cs_assertions;
  } else {
    ++cs_releases;
  }
}

HAL_StatusTypeDef HAL_SPI_TransmitReceive(SPI_HandleTypeDef *spi,
                                          uint8_t *tx, uint8_t *rx,
                                          uint16_t size, uint32_t timeout)
{
  (void)spi;
  (void)tx;
  (void)timeout;
  ++transfer_count;
  if (transfer_status != HAL_OK) {
    return transfer_status;
  }
  if (size != 2U) {
    return HAL_ERROR;
  }
  rx[0] = frame[0];
  rx[1] = frame[1];
  return HAL_OK;
}

static void expect_frame(uint8_t hi, uint8_t lo, int expected, const char *name)
{
  int16_t actual = 0;
  frame[0] = hi;
  frame[1] = lo;
  transfer_status = HAL_OK;
  cs_state = GPIO_PIN_SET;
  if (TMP125_ReadCenti(&actual) != HAL_OK || actual != expected ||
      cs_state != GPIO_PIN_SET) {
    fprintf(stderr, "%s: got %d (status/cs failure)\n", name, actual);
    exit(EXIT_FAILURE);
  }
}

static void expect_error(uint8_t hi, uint8_t lo, const char *name)
{
  int16_t actual = 0;
  frame[0] = hi;
  frame[1] = lo;
  transfer_status = HAL_OK;
  if (TMP125_ReadCenti(&actual) != HAL_ERROR || cs_state != GPIO_PIN_SET) {
    fprintf(stderr, "%s: invalid frame accepted\n", name);
    exit(EXIT_FAILURE);
  }
}

int main(void)
{
  expect_frame(0x0c, 0x80, 2500, "25.00 C");
  expect_frame(0x0c, 0xbf, 2525, "25.25 C");
  expect_frame(0x00, 0x00, 0, "0 C");
  expect_frame(0x7f, 0xff, -25, "-0.25 C");
  expect_frame(0x7b, 0x00, -1000, "-10 C");
  expect_error(0x80, 0x00, "D15 set");
  expect_error(0x0c, 0x20, "D4:D0 mismatch");
  expect_error(0x3f, 0x00, "above range");
  expect_error(0x6b, 0x80, "below range");

  transfer_status = HAL_ERROR;
  if (TMP125_ReadCenti(&(int16_t){0}) != HAL_ERROR || cs_state != GPIO_PIN_SET) {
    fprintf(stderr, "SPI failure did not release CS\n");
    return EXIT_FAILURE;
  }
  unsigned before = transfer_count;
  if (TMP125_ReadCenti(NULL) != HAL_ERROR || transfer_count != before) {
    fprintf(stderr, "null output argument was not rejected\n");
    return EXIT_FAILURE;
  }
  if (cs_assertions != cs_releases || cs_assertions < 9U) {
    fprintf(stderr, "CS transitions unbalanced (%u/%u)\n", cs_assertions, cs_releases);
    return EXIT_FAILURE;
  }
  puts("TMP125 host vectors: PASS");
  return EXIT_SUCCESS;
}
