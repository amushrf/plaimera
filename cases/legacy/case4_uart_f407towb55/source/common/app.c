/* The application: the same file on both boards, outside the migration. */
#include "app.h"
#include "uart_port.h"

int16_t app_sample(uint32_t n)
{
  static const int16_t samples[] = {2150, 2155, 2149, -525, 0, 10000};
  return samples[n % (sizeof samples / sizeof samples[0])];
}

bool app_send(int16_t centi)
{
  uint8_t text[12];
  uint16_t n = 0U;
  const uint32_t value = centi < 0 ? (uint32_t)-(int32_t)centi : (uint32_t)centi;

  text[n++] = 'T';
  text[n++] = '=';
  if (centi < 0) {
    text[n++] = '-';
  }
  if (value >= 10000U) {
    text[n++] = (uint8_t)('0' + value / 10000U);
  }
  if (value >= 1000U) {
    text[n++] = (uint8_t)('0' + value / 1000U % 10U);
  }
  text[n++] = (uint8_t)('0' + value / 100U % 10U);
  text[n++] = '.';
  text[n++] = (uint8_t)('0' + value / 10U % 10U);
  text[n++] = (uint8_t)('0' + value % 10U);
  text[n++] = '\r';
  text[n++] = '\n';
  return uart_port_send(text, n);
}
