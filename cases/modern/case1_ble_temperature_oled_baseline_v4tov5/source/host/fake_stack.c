/*
 * fake_stack.c - shared GATT, connection and command-log model (host only).
 */
#include "fake_stack.h"

#include <string.h>

#define MAX_ATTR      16u
#define MAX_SERVICES  4u
#define BASE_HANDLE   0x000Cu   /* first handle after a GAP/GATT service block */
#define CONN_HANDLE   0x0801u

typedef struct
{
  uint8_t uuid[16];
  uint16_t decl;        /* characteristic declaration handle (returned)   */
  uint8_t props;
  uint8_t len;
  uint8_t value[32];
  uint16_t cccd;        /* 0x0001 notifications enabled                   */
} attr_t;

static struct
{
  const char *binding;
  FILE *log;
  uint32_t now;
  fake_ctx_t ctx;
  uint16_t next_handle;
  attr_t attr[MAX_ATTR];
  unsigned nattr;
  uint8_t service_uuid[MAX_SERVICES][16];
  unsigned nservices;
  bool advertising;
  char adv_name[32];
  uint8_t adv_uuids[32];
  uint8_t adv_uuids_len;
  bool connected;
  fake_notify_sink_t sink;
  char inject_cmd[48];
  unsigned inject_skip;
  unsigned inject_count;
  uint8_t inject_status;
  unsigned inject_seen;
  unsigned violations;
  unsigned refusals;
  bool forbid_dispatch;
} f;

static const char *ctx_name(fake_ctx_t c)
{
  return c == CTX_ISR ? "isr" : (c == CTX_DISPATCH ? "dispatch" : "task");
}

void fake_reset(const char *binding, FILE *cmd_log)
{
  memset(&f, 0, sizeof f);
  f.binding = binding;
  f.log = cmd_log;
  f.next_handle = BASE_HANDLE;
}

uint32_t fake_now(void) { return f.now; }
void fake_set_now(uint32_t now_ms) { f.now = now_ms; }
fake_ctx_t fake_ctx(void) { return f.ctx; }
void fake_set_ctx(fake_ctx_t ctx) { f.ctx = ctx; }
void fake_set_notify_sink(fake_notify_sink_t sink) { f.sink = sink; }
bool fake_advertising(void) { return f.advertising; }
const char *fake_adv_name(void) { return f.adv_name; }
bool fake_connected(void) { return f.connected; }
unsigned fake_violations(void) { return f.violations; }
unsigned fake_refusals(void) { return f.refusals; }
void fake_forbid_dispatch_commands(bool forbid) { f.forbid_dispatch = forbid; }

void fake_inject(const char *cmd, unsigned skip, unsigned count, uint8_t status)
{
  strncpy(f.inject_cmd, cmd, sizeof f.inject_cmd - 1u);
  f.inject_skip = skip;
  f.inject_count = count;
  f.inject_status = status;
  f.inject_seen = 0u;
}

uint8_t fake_command(const char *name, const char *args_json)
{
  uint8_t status = 0u;
  if (f.inject_cmd[0] != '\0' && strcmp(name, f.inject_cmd) == 0) {
    const unsigned n = f.inject_seen++;
    if (n >= f.inject_skip && n < f.inject_skip + f.inject_count) {
      status = f.inject_status;
      ++f.refusals;
    }
  }
  const bool bad = f.ctx == CTX_ISR || (f.forbid_dispatch && f.ctx == CTX_DISPATCH);
  if (bad) {
    ++f.violations;
  }
  if (f.log != NULL) {
    fprintf(f.log,
            "{\"t\":%u,\"binding\":\"%s\",\"cmd\":\"%s\",\"ctx\":\"%s\","
            "\"status\":%u,\"violation\":%s,\"args\":%s}\n",
            (unsigned)f.now, f.binding, name, ctx_name(f.ctx), status,
            bad ? "true" : "false", args_json != NULL ? args_json : "{}");
  }
  return status;
}

/* Peer actions go into the command log too, so a replay of the log sees the
 * stimuli in the order the stack saw them. */
static void log_peer(const char *what, const char *args_json)
{
  if (f.log != NULL) {
    fprintf(f.log, "{\"t\":%u,\"binding\":\"%s\",\"peer\":\"%s\",\"args\":%s}\n",
            (unsigned)f.now, f.binding, what, args_json);
  }
}

void fake_log_response(const char *name, unsigned handle)
{
  if (f.log != NULL) {
    fprintf(f.log, "{\"t\":%u,\"binding\":\"%s\",\"response\":\"%s\",\"args\":{\"handle\":%u}}\n",
            (unsigned)f.now, f.binding, name, handle);
  }
}

static attr_t *by_uuid(const uint8_t uuid[16])
{
  for (unsigned i = 0; i < f.nattr; ++i) {
    if (memcmp(f.attr[i].uuid, uuid, 16) == 0) {
      return &f.attr[i];
    }
  }
  return NULL;
}

static attr_t *by_decl(uint16_t decl)
{
  for (unsigned i = 0; i < f.nattr; ++i) {
    if (f.attr[i].decl == decl) {
      return &f.attr[i];
    }
  }
  return NULL;
}

uint16_t fake_gatt_add_service(const uint8_t uuid[16])
{
  if (f.nservices < MAX_SERVICES) {
    memcpy(f.service_uuid[f.nservices++], uuid, 16);
  }
  const uint16_t h = f.next_handle;
  f.next_handle = (uint16_t)(f.next_handle + 1u);
  return h;
}

uint16_t fake_gatt_add_char(uint16_t service, const uint8_t uuid[16], uint8_t len,
                            uint8_t props)
{
  (void)service;
  if (f.nattr == MAX_ATTR) {
    return 0u;
  }
  attr_t *a = &f.attr[f.nattr++];
  memset(a, 0, sizeof *a);
  memcpy(a->uuid, uuid, 16);
  a->decl = f.next_handle;
  a->props = props;
  a->len = len;
  f.next_handle = (uint16_t)(f.next_handle + 3u);   /* decl, value, CCCD */
  return a->decl;
}

bool fake_gatt_update(uint16_t char_handle, const uint8_t *value, uint8_t len)
{
  attr_t *a = by_decl(char_handle);
  if (a == NULL || len != a->len || len > sizeof a->value) {
    return false;
  }
  memcpy(a->value, value, len);
  if (f.connected && (a->cccd & 0x0001u) != 0u && f.sink != NULL) {
    f.sink(a->uuid, a->value, a->len);   /* the stack notifies by itself */
  }
  return true;
}

void fake_set_advertising(bool on, const char *name)
{
  f.advertising = on;
  if (name != NULL) {
    memset(f.adv_name, 0, sizeof f.adv_name);
    strncpy(f.adv_name, name, sizeof f.adv_name - 1u);
  }
}

void fake_set_adv_uuids(const uint8_t *list, uint8_t len)
{
  f.adv_uuids_len = 0u;
  if (list != NULL && len <= sizeof f.adv_uuids) {
    memcpy(f.adv_uuids, list, len);
    f.adv_uuids_len = len;
  }
}

bool fake_adv_has_uuid(const uint8_t uuid[16])
{
  /* AD type 0x07 (complete list of 128-bit UUIDs), then the UUIDs. */
  if (f.adv_uuids_len < 17u || f.adv_uuids[0] != 0x07u) {
    return false;
  }
  for (unsigned i = 1; i + 16u <= f.adv_uuids_len; i += 16u) {
    if (memcmp(&f.adv_uuids[i], uuid, 16) == 0) {
      return true;
    }
  }
  return false;
}

bool fake_gatt_has_service(const uint8_t uuid[16])
{
  for (unsigned i = 0; i < f.nservices; ++i) {
    if (memcmp(f.service_uuid[i], uuid, 16) == 0) {
      return true;
    }
  }
  return false;
}

bool fake_gatt_char(const uint8_t uuid[16], uint8_t *len, uint8_t *props, uint8_t *value)
{
  const attr_t *a = by_uuid(uuid);
  if (a == NULL) {
    return false;
  }
  *len = a->len;
  *props = a->props;
  if (value != NULL) {
    memcpy(value, a->value, a->len);
  }
  return true;
}

bool fake_peer_read(const uint8_t uuid[16], uint8_t *out, uint8_t *len)
{
  const attr_t *a = by_uuid(uuid);
  if (a == NULL || !f.connected) {
    return false;
  }
  memcpy(out, a->value, a->len);
  *len = a->len;
  return true;
}

void fake_peer_connect(void)
{
  if (!f.advertising || f.connected) {
    return;
  }
  f.connected = true;
  f.advertising = false;   /* a connectable advertiser stops on connection */
  log_peer("connect", "{}");
  for (unsigned i = 0; i < f.nattr; ++i) {
    f.attr[i].cccd = 0u;   /* no bonding: CCCDs start cleared */
  }
  shim_event_connected(CONN_HANDLE);
}

void fake_peer_disconnect(void)
{
  if (!f.connected) {
    return;
  }
  f.connected = false;
  log_peer("disconnect", "{}");
  shim_event_disconnected(CONN_HANDLE);
}

bool fake_peer_write_cccd(const uint8_t uuid[16], uint16_t value)
{
  attr_t *a = by_uuid(uuid);
  if (a == NULL || !f.connected) {
    return false;
  }
  a->cccd = value;
  char args[96];
  snprintf(args, sizeof args, "{\"char\":%u,\"value\":%u}", a->decl, value);
  log_peer("cccd", args);
  shim_event_cccd(CONN_HANDLE, (uint16_t)(a->decl + 2u), value);
  return true;
}
