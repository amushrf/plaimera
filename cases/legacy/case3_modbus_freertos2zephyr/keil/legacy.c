/* FreeModbus eMBRegInputCB subset, first input register only.
 * Stack validates the request CRC and converts PDU address 0 to callback 1. */
#include <stdint.h>
static int input_cb(uint8_t *out, uint16_t address, uint16_t count, int16_t sample) {
    if (!out || address != 1 || count != 1) return -1;
    out[0] = (uint8_t)((uint16_t)sample >> 8);
    out[1] = (uint8_t)sample;
    return 0;
}

static uint16_t rtu_crc(const uint8_t *data, unsigned len) {
    uint16_t crc = 0xffff;
    while (len--) {
        crc ^= *data++;
        for (unsigned i = 0; i < 8; ++i)
            crc = (uint16_t)((crc >> 1) ^ ((crc & 1u) ? 0xa001u : 0u));
    }
    return crc;
}

/* One FC04 happy path plus silent rejection. See full case for exceptions. */
static unsigned read_temp(const uint8_t *q, unsigned n, int16_t sample, uint8_t out[7]) {
    if (n != 8 || q[0] != 10 || q[1] != 4 || rtu_crc(q, n)) return 0;
    if (q[2] || q[3] || q[4] || q[5] != 1) return 0;
    out[0] = 10;
    out[1] = 4;
    out[2] = 2;
    if (input_cb(out + 3, 1, 1, sample)) return 0;
    uint16_t crc = rtu_crc(out, 5);
    out[5] = (uint8_t)crc;
    out[6] = (uint8_t)(crc >> 8);
    return 7;
}

int legacy_check(void) {
    uint8_t q[8] = {10, 4, 0, 0, 0, 1, 0x30, 0xb1};
    uint8_t out[7];
    if (read_temp(q, 8, -525, out) != 7 || out[3] != 0xfd || out[4] != 0xf3 || rtu_crc(out, 7)) return 1;
    q[6] ^= 1;
    if (read_temp(q, 8, 0, out) || read_temp(q, 7, 0, out)) return 2;
    if (!input_cb(out, 0, 1, 0) || !input_cb(out, 1, 2, 0)) return 3;
    return 0;
}
