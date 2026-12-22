/*
 * tmp125.h - decode one 16-bit TMP125 frame (TI TMP125, SPI, 10 bits,
 * 0.25 degC). The SPI transfer itself is board code; this part is portable.
 *
 * Frame: D15 = 0, D14..D5 = temperature in two's complement, 0.25 degC per
 * LSB, D4..D0 = copies of D5. Keep SI low while clocking: SI high on the third
 * rising SCK edge puts the sensor into shutdown.
 */
#ifndef TMP125_H
#define TMP125_H

#include <stdbool.h>
#include <stdint.h>

/* Returns false for a malformed frame or a value outside -40..125 degC. */
bool tmp125_decode(uint8_t hi, uint8_t lo, int16_t *centi);

#endif /* TMP125_H */
