/* TEMP-1 application seam. Supply TMP125 centidegrees from the board driver. */
#include <stdint.h>
typedef struct {
    uint32_t last_ms;
    uint8_t value[2];
    uint8_t connected, subscribed;
} Publisher;

static void link_changed(Publisher *p, uint8_t connected) {
    p->connected = connected;
    p->subscribed = 0;
}

/* 0 = no update, 1 = update readable value, 2 = update and notify.
 * In production aci_gatt_update_char_value performs the update and
 * the BlueNRG stack itself applies the CCCD. Never send a second packet. */
static unsigned sample(Publisher *p, uint32_t now, int16_t centi, int valid) {
    if ((uint32_t)(now - p->last_ms) < 1000u) return 0;
    p->last_ms = now;
    if (!valid) return 0;
    p->value[0] = (uint8_t)centi;
    p->value[1] = (uint8_t)((uint16_t)centi >> 8);
    return p->connected && p->subscribed ? 2u : 1u;
}

int legacy_check(void) {
    Publisher p;
    p.last_ms = 0u - 1000u;
    link_changed(&p, 0);
    if (sample(&p, 0, 2150, 1) != 1 || p.value[0] != 0x66 || p.value[1] != 8) return 1;
    link_changed(&p, 1);
    if (sample(&p, 999, 0, 1) != 0 || sample(&p, 1000, 2175, 1) != 1) return 2;
    p.subscribed = 1;
    if (sample(&p, 2000, -525, 1) != 2 || p.value[0] != 0xf3 || p.value[1] != 0xfd) return 3;
    if (sample(&p, 3000, 0, 0) || p.value[0] != 0xf3) return 4;
    link_changed(&p, 0);
    if (sample(&p, 4000, 2200, 1) != 1) return 5;
    link_changed(&p, 1);
    return sample(&p, 5000, 2150, 1) == 1 ? 0 : 6;
}
