/*
 * bnrg_fake.c - BlueNRG-MS dialect over fake_stack (host only).
 *
 * Events are queued like the SPI IRQ path does and delivered when the main
 * loop calls hci_user_evt_proc(), in "dispatch" context. The legacy binding
 * must not issue ACI commands from there (fake_forbid_dispatch_commands).
 */
#include "fake_stack.h"
#include "bnrg_stub.h"

#include <stdio.h>
#include <string.h>

#define QLEN 16u
#define PKT_MAX 64u

static void (*user_cb)(void *);
static uint8_t queue[QLEN][PKT_MAX];
static unsigned qhead;
static unsigned qcount;

static void hexs(char *out, size_t cap, const uint8_t *v, unsigned n)
{
  size_t k = 0;
  for (unsigned i = 0; i < n && k + 3 < cap; ++i) {
    k += (size_t)snprintf(out + k, cap - k, "%02x", v[i]);
  }
  out[k] = '\0';
}

static void enqueue(const uint8_t *pkt, unsigned len)
{
  if (qcount == QLEN || len > PKT_MAX) {
    return;
  }
  memcpy(queue[(qhead + qcount) % QLEN], pkt, len);
  ++qcount;
}

/* ---- X-CUBE-BLE1 API ------------------------------------------------------ */

void hci_init(void (*UserEvtRx)(void *pData), void *pConf)
{
  (void)pConf;
  user_cb = UserEvtRx;
  qhead = 0u;
  qcount = 0u;
  (void)fake_command("hci_init", "{}");
}

int hci_reset(void)
{
  return fake_command("hci_reset", "{}");
}

void hci_user_evt_proc(void)
{
  while (qcount > 0u) {
    uint8_t pkt[PKT_MAX];
    memcpy(pkt, queue[qhead], PKT_MAX);
    qhead = (qhead + 1u) % QLEN;
    --qcount;
    const fake_ctx_t saved = fake_ctx();
    fake_set_ctx(CTX_DISPATCH);
    if (user_cb != NULL) {
      user_cb(pkt);
    }
    fake_set_ctx(saved);
  }
}

tBleStatus aci_hal_read_config_data(uint8_t offset, uint16_t data_len,
                                    uint8_t *data_len_out_p, uint8_t *data)
{
  char a[64];
  snprintf(a, sizeof a, "{\"offset\":%u}", offset);
  const uint8_t st = fake_command("aci_hal_read_config_data", a);
  if (st == 0u && offset == CONFIG_DATA_RANDOM_ADDRESS && data_len >= 6u) {
    const uint8_t addr[6] = {0x11, 0x22, 0x33, 0x44, 0x55, 0xC6}; /* static random */
    memcpy(data, addr, 6);
    *data_len_out_p = 6u;
  }
  return st;
}

tBleStatus aci_gatt_init(void)
{
  return fake_command("aci_gatt_init", "{}");
}

tBleStatus aci_gap_init_IDB05A1(uint8_t role, uint8_t privacy_enabled,
                                uint8_t device_name_char_len, uint16_t *service_handle,
                                uint16_t *dev_name_char_handle,
                                uint16_t *appearance_char_handle)
{
  char a[96];
  snprintf(a, sizeof a, "{\"role\":%u,\"privacy\":%u,\"name_len\":%u}", role,
           privacy_enabled, device_name_char_len);
  const uint8_t st = fake_command("aci_gap_init", a);
  *service_handle = 0x0005u;          /* GAP service block below 0x000C */
  *dev_name_char_handle = 0x0006u;
  *appearance_char_handle = 0x0008u;
  return st;
}

tBleStatus aci_gatt_add_serv(uint8_t service_uuid_type, const uint8_t *service_uuid,
                             uint8_t service_type, uint8_t max_attr_records,
                             uint16_t *serviceHandle)
{
  char u[40];
  char a[128];
  hexs(u, sizeof u, service_uuid, 16);
  snprintf(a, sizeof a, "{\"uuid_type\":%u,\"uuid\":\"%s\",\"type\":%u,\"records\":%u}",
           service_uuid_type, u, service_type, max_attr_records);
  const uint8_t st = fake_command("aci_gatt_add_serv", a);
  if (st == 0u) {
    *serviceHandle = fake_gatt_add_service(service_uuid);
    fake_log_response("aci_gatt_add_serv", *serviceHandle);
  }
  return st;
}

tBleStatus aci_gatt_add_char(uint16_t serviceHandle, uint8_t charUuidType,
                             const uint8_t *charUuid, uint8_t charValueLen,
                             uint8_t charProperties, uint8_t secPermissions,
                             uint8_t gattEvtMask, uint8_t encryKeySize,
                             uint8_t isVariable, uint16_t *charHandle)
{
  char u[40];
  char a[200];
  hexs(u, sizeof u, charUuid, 16);
  snprintf(a, sizeof a,
           "{\"service\":%u,\"uuid_type\":%u,\"uuid\":\"%s\",\"len\":%u,\"props\":%u,"
           "\"perm\":%u,\"evt_mask\":%u,\"key\":%u,\"variable\":%u}",
           serviceHandle, charUuidType, u, charValueLen, charProperties, secPermissions,
           gattEvtMask, encryKeySize, isVariable);
  const uint8_t st = fake_command("aci_gatt_add_char", a);
  if (st == 0u) {
    *charHandle = fake_gatt_add_char(serviceHandle, charUuid, charValueLen, charProperties);
    fake_log_response("aci_gatt_add_char", *charHandle);
  }
  return st;
}

tBleStatus aci_gatt_update_char_value(uint16_t servHandle, uint16_t charHandle,
                                      uint8_t charValOffset, uint8_t charValueLen,
                                      const void *charValue)
{
  char v[80];
  char a[160];
  hexs(v, sizeof v, charValue, charValueLen);
  snprintf(a, sizeof a, "{\"service\":%u,\"char\":%u,\"offset\":%u,\"value\":\"%s\"}",
           servHandle, charHandle, charValOffset, v);
  uint8_t st = fake_command("aci_gatt_update_char_value", a);
  if (st == 0u && charHandle >= 0x000Cu &&
      !fake_gatt_update(charHandle, charValue, charValueLen)) {
    st = BLE_STATUS_ERROR;
  }
  return st;
}

tBleStatus aci_gap_set_discoverable(uint8_t AdvType, uint16_t AdvIntervMin,
                                    uint16_t AdvIntervMax, uint8_t OwnAddrType,
                                    uint8_t AdvFilterPolicy, uint8_t LocalNameLen,
                                    const char *LocalName, uint8_t ServiceUUIDLen,
                                    uint8_t *ServiceUUIDList, uint16_t SlaveConnIntervMin,
                                    uint16_t SlaveConnIntervMax)
{
  char name[32] = {0};
  char uuids[48];
  char a[256];
  if (LocalNameLen > 1u && LocalNameLen < sizeof name) {
    memcpy(name, LocalName + 1, LocalNameLen - 1u);   /* skip the AD type */
  }
  hexs(uuids, sizeof uuids, ServiceUUIDList, ServiceUUIDLen);
  snprintf(a, sizeof a,
           "{\"type\":%u,\"imin\":%u,\"imax\":%u,\"own_addr\":%u,\"filter\":%u,"
           "\"name\":\"%s\",\"uuids\":\"%s\",\"cmin\":%u,\"cmax\":%u}",
           AdvType, AdvIntervMin, AdvIntervMax, OwnAddrType, AdvFilterPolicy, name, uuids,
           SlaveConnIntervMin, SlaveConnIntervMax);
  const uint8_t st = fake_command("aci_gap_set_discoverable", a);
  if (st == 0u) {
    fake_set_advertising(true, name);
    fake_set_adv_uuids(ServiceUUIDList, ServiceUUIDLen);
  }
  return st;
}

void HAL_Delay(uint32_t ms)
{
  fake_set_now(fake_now() + ms);
}

uint32_t HAL_GetTick(void)
{
  return fake_now();
}

/* ---- events, built with the X-CUBE-BLE1 layouts --------------------------- */

void shim_event_connected(uint16_t conn_handle)
{
  uint8_t pkt[PKT_MAX] = {0};
  hci_uart_pckt *u = (hci_uart_pckt *)pkt;
  u->type = HCI_EVENT_PKT;
  hci_event_pckt *e = (hci_event_pckt *)u->data;
  e->evt = EVT_LE_META_EVENT;
  e->plen = 1u + (uint8_t)sizeof(evt_le_connection_complete);
  evt_le_meta_event *m = (evt_le_meta_event *)e->data;
  m->subevent = EVT_LE_CONN_COMPLETE;
  evt_le_connection_complete *c = (evt_le_connection_complete *)m->data;
  c->status = BLE_STATUS_SUCCESS;
  c->handle = conn_handle;
  enqueue(pkt, sizeof pkt);
}

void shim_event_disconnected(uint16_t conn_handle)
{
  uint8_t pkt[PKT_MAX] = {0};
  hci_uart_pckt *u = (hci_uart_pckt *)pkt;
  u->type = HCI_EVENT_PKT;
  hci_event_pckt *e = (hci_event_pckt *)u->data;
  e->evt = EVT_DISCONN_COMPLETE;
  e->plen = (uint8_t)sizeof(evt_disconn_complete);
  evt_disconn_complete *d = (evt_disconn_complete *)e->data;
  d->status = 0u;
  d->handle = conn_handle;
  d->reason = 0x13u;   /* remote user terminated connection */
  fake_set_advertising(false, NULL);
  enqueue(pkt, sizeof pkt);
}

void shim_event_cccd(uint16_t conn_handle, uint16_t cccd_handle, uint16_t value)
{
  uint8_t pkt[PKT_MAX] = {0};
  hci_uart_pckt *u = (hci_uart_pckt *)pkt;
  u->type = HCI_EVENT_PKT;
  hci_event_pckt *e = (hci_event_pckt *)u->data;
  e->evt = EVT_VENDOR;
  evt_blue_aci *b = (evt_blue_aci *)e->data;
  b->ecode = EVT_BLUE_GATT_ATTRIBUTE_MODIFIED;
  evt_gatt_attr_modified_IDB05A1 *m = (evt_gatt_attr_modified_IDB05A1 *)b->data;
  m->conn_handle = conn_handle;
  m->attr_handle = cccd_handle;
  m->data_length = 2u;
  m->offset = 0u;
  m->att_data[0] = (uint8_t)value;
  m->att_data[1] = (uint8_t)(value >> 8);
  e->plen = (uint8_t)(2u + sizeof *m + 2u);
  enqueue(pkt, sizeof pkt);
}
