/*
 * tmp125.c - TMP125 frame decoder, moved out of the legacy board code
 * (amushrf/blev4_bluenrg_temp Core/Src/tmp125.c) so both boards share it.
 */
#include "tmp125.h"

#include <stddef.h>

bool tmp125_decode(uint8_t hi, uint8_t lo, int16_t *centi)
{
  if (centi == NULL) {
    return false;
  }
  const uint16_t raw = (uint16_t)(((uint16_t)hi << 8) | lo);
  const uint16_t repeated = (raw & 0x20u) ? 0x1Fu : 0u;
  if ((raw & 0x8000u) != 0u || (raw & 0x1Fu) != repeated) {
    return false;
  }
  int16_t quarter = (int16_t)((raw >> 5) & 0x03FFu);
  if ((quarter & 0x0200) != 0) {
    quarter = (int16_t)(quarter - 1024);
  }
  const int16_t c = (int16_t)(quarter * 25);
  if (c < -4000 || c > 12500) {
    return false;
  }
  *centi = c;
  return true;
}
