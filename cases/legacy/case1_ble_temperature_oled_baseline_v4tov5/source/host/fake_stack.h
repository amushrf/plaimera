/*
 * fake_stack.h - host model of "the other side of the ACI": a GATT database,
 * a connection, CCCDs and a scripted central (the BLE peer).
 *
 * Two thin shims put a vendor dialect on top of it:
 *   bnrg_fake.c  BlueNRG-MS calls and events (X-CUBE-BLE1 names and layouts)
 *   wb_fake.c    STM32WB CPU2 calls and events (STM32CubeWB names and layouts)
 * so the real bindings (port_bluenrgms.c, custom_stm.c, custom_app.c) run
 * unchanged on the host. Every ACI call is logged with the context it came
 * from (task, dispatch, isr) for the Plaimera replay and rule checks.
 *
 * This is a model with origin "host_model". It proves nothing about radio,
 * timing or the real CPU2 firmware.
 */
#ifndef FAKE_STACK_H
#define FAKE_STACK_H

#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>

typedef enum { CTX_TASK = 0, CTX_DISPATCH = 1, CTX_ISR = 2 } fake_ctx_t;

/* ---- used by the shims ---------------------------------------------------- */
void fake_reset(const char *binding, FILE *cmd_log);
uint32_t fake_now(void);
void fake_set_now(uint32_t now_ms);
fake_ctx_t fake_ctx(void);
void fake_set_ctx(fake_ctx_t ctx);

/* Log one command and return its scripted status (0 unless injected). */
uint8_t fake_command(const char *name, const char *args_json);
/* Log the handle a successful add command returned (for the replay model). */
void fake_log_response(const char *name, unsigned handle);

/* GATT database: handles follow both ST stacks (declaration, value, CCCD). */
uint16_t fake_gatt_add_service(const uint8_t uuid[16]);
uint16_t fake_gatt_add_char(uint16_t service, const uint8_t uuid[16], uint8_t len,
                            uint8_t props);
bool fake_gatt_update(uint16_t char_handle, const uint8_t *value, uint8_t len);

void fake_set_advertising(bool on, const char *name);
/* The 128-bit UUID list of the advertising data (AD type byte first). */
void fake_set_adv_uuids(const uint8_t *list, uint8_t len);
bool fake_connected(void);

/* Inject refusals: the first `count` calls of `cmd` after `skip` calls return
 * `status`. One rule at a time; enough for the scripted scenarios. */
void fake_inject(const char *cmd, unsigned skip, unsigned count, uint8_t status);

/* ---- used by the scripted central (peer.c) -------------------------------- */
typedef void (*fake_notify_sink_t)(const uint8_t uuid[16], const uint8_t *value,
                                   uint8_t len);
void fake_set_notify_sink(fake_notify_sink_t sink);
bool fake_advertising(void);
const char *fake_adv_name(void);
bool fake_adv_has_uuid(const uint8_t uuid[16]);
/* GATT database inspection for the scoped checks. */
bool fake_gatt_has_service(const uint8_t uuid[16]);
bool fake_gatt_char(const uint8_t uuid[16], uint8_t *len, uint8_t *props, uint8_t *value);
bool fake_peer_read(const uint8_t uuid[16], uint8_t *out, uint8_t *len);
/* Connection and CCCD changes; the shim turns them into vendor events. */
void fake_peer_connect(void);
void fake_peer_disconnect(void);
bool fake_peer_write_cccd(const uint8_t uuid[16], uint16_t value);

/* Implemented by each shim: queue or deliver the vendor event. */
void shim_event_connected(uint16_t conn_handle);
void shim_event_disconnected(uint16_t conn_handle);
void shim_event_cccd(uint16_t conn_handle, uint16_t cccd_handle, uint16_t value);

/* Count of ACI commands issued from interrupt context (a defect if > 0) and,
 * for bindings that forbid it, from inside the event dispatcher. */
unsigned fake_violations(void);
void fake_forbid_dispatch_commands(bool forbid);

/* Number of commands that returned an injected refusal. */
unsigned fake_refusals(void);

#endif /* FAKE_STACK_H */
