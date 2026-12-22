/* Central/GATT client. The radio adapter filters UUIDs and decodes events. */
#include <stdint.h>
enum phase { SCAN, CONNECTING, DISCOVERING, ENABLING, LISTENING };
enum event { MATCH, CONNECTED, FOUND_TEMP, WRITE_OK, NOTIFY, LOST, FAILED };
enum action { IGNORE, CONNECT, DISCOVER, WRITE_CCCD_01_00, ACCEPT, SCAN_AGAIN, DISCONNECT };
typedef struct {
    enum phase state;
    uint16_t value_handle, cccd_handle;
    int32_t centi;
} Client;

static enum action handle(Client *c, enum event e, uint16_t attr,
                          uint16_t cccd, const uint8_t *data, unsigned len) {
    if (e == LOST || e == FAILED) {
        enum action next = e == FAILED && c->state >= DISCOVERING ? DISCONNECT : SCAN_AGAIN;
        c->state = SCAN;
        c->value_handle = c->cccd_handle = 0;
        return next;
    }
    if (c->state == SCAN && e == MATCH) {
        c->state = CONNECTING;
        return CONNECT;
    }
    if (c->state == CONNECTING && e == CONNECTED) {
        c->state = DISCOVERING;
        return DISCOVER;
    }
    if (c->state == DISCOVERING && e == FOUND_TEMP && attr && cccd > attr) {
        c->value_handle = attr;
        c->cccd_handle = cccd;
        c->state = ENABLING;
        return WRITE_CCCD_01_00;
    }
    if (c->state == ENABLING && e == WRITE_OK && attr == c->cccd_handle) {
        c->state = LISTENING;
    }
    if (c->state == LISTENING && e == NOTIFY && attr == c->value_handle && data && len == 2) {
        int32_t raw = data[0] | ((int32_t)data[1] << 8);
        c->centi = raw >= 32768 ? raw - 65536 : raw;
        return ACCEPT;
    }
    return IGNORE;
}

int legacy_check(void) {
    Client c;
    const uint8_t negative[2] = {0xf3, 0xfd};
    if (handle(&c, LOST, 0, 0, 0, 0) != SCAN_AGAIN) return 1;
    if (handle(&c, MATCH, 0, 0, 0, 0) != CONNECT) return 2;
    if (handle(&c, CONNECTED, 0, 0, 0, 0) != DISCOVER) return 3;
    if (handle(&c, FOUND_TEMP, 12, 15, 0, 0) != WRITE_CCCD_01_00) return 4;
    if (handle(&c, NOTIFY, 12, 0, negative, 2) != IGNORE) return 5;
    handle(&c, WRITE_OK, 15, 0, 0, 0);
    if (handle(&c, NOTIFY, 13, 0, negative, 2) != IGNORE ||
        handle(&c, NOTIFY, 12, 0, negative, 1) != IGNORE) return 6;
    if (handle(&c, NOTIFY, 12, 0, negative, 2) != ACCEPT || c.centi != -525) return 7;
    handle(&c, LOST, 0, 0, 0, 0);
    return c.value_handle || c.cccd_handle || handle(&c, NOTIFY, 12, 0, negative, 2) != IGNORE;
}
