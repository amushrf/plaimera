#include "port_bluenrgms.h"
#include "tsvc_port.h"
#include "temperature_contract.h"

#include "main.h"
#include "hci.h"
#include "hci_le.h"
#include "hci_const.h"
#include "link_layer.h"
#include "bluenrg_def.h"
#include "bluenrg_aci_const.h"
#include "bluenrg_gap.h"
#include "bluenrg_gap_aci.h"
#include "bluenrg_gatt_aci.h"
#include "bluenrg_gatt_server.h"
#include "bluenrg_hal_aci.h"

#include <stdbool.h>
#include <stddef.h>
#include <string.h>

#define CCCD_OFFSET          2u      /* declaration, value, then CCCD        */
#define SERVICE_RECORDS      4u      /* service, declaration, value, CCCD */
#define ADV_INTERVAL_MIN     0x00a0u /* 100 ms in 0.625 ms units, as legacy  */
#define ADV_INTERVAL_MAX     0x00f0u /* 150 ms                               */
#define ADV_RETRY_MS         1000u

static uint16_t service_handle;
static uint16_t temp_handle;
static uint8_t init_status = BLE_STATUS_ERROR;

static volatile bool link_up;
static bool adv_pending;
static uint32_t adv_refused_ms;
static bool adv_attempted;
static bool fault;

static const char adv_name[] = {
  AD_TYPE_COMPLETE_LOCAL_NAME, 'F', '4', '-', 'T'
};

static tBleStatus start_advertising(void)
{
  uint8_t services[17] = {AD_TYPE_128_BIT_SERV_UUID_CMPLT_LIST};
  memcpy(&services[1], temperature_uuid_service, 16);
  return aci_gap_set_discoverable(ADV_IND, ADV_INTERVAL_MIN, ADV_INTERVAL_MAX,
                                  STATIC_RANDOM_ADDR, NO_WHITE_LIST_USE,
                                  sizeof(adv_name), adv_name,
                                  sizeof(services), services, 0U, 0U);
}

static void on_attribute_modified(const evt_gatt_attr_modified_IDB05A1 *m)
{
  if (m->data_length < 1u) {
    return;
  }
  const bool notify = (m->att_data[0] & 0x01u) != 0u;
  if (m->attr_handle == (uint16_t)(temp_handle + CCCD_OFFSET)) {
    tsvc_on_cccd(TSVC_TEMP, notify);
  }
}

/* Registered with hci_init(); runs inside hci_user_evt_proc(). */
static void OnHciEvent(void *data)
{
  const hci_uart_pckt *packet = data;
  if (packet == NULL || packet->type != HCI_EVENT_PKT) {
    return;
  }
  const hci_event_pckt *event = (const void *)packet->data;
  if (event->evt == EVT_DISCONN_COMPLETE) {
    link_up = false;
    adv_pending = true;   /* the peripheral advertises; the central reconnects */
    tsvc_on_link(false);
  } else if (event->evt == EVT_LE_META_EVENT) {
    const evt_le_meta_event *meta = (const void *)event->data;
    if (meta->subevent == EVT_LE_CONN_COMPLETE) {
      const evt_le_connection_complete *c = (const void *)meta->data;
      if (c->status == BLE_STATUS_SUCCESS) {
        link_up = true;
        adv_pending = false;
        tsvc_on_link(true);
      } else {
        adv_pending = true;
      }
    }
  } else if (event->evt == EVT_VENDOR) {
    const evt_blue_aci *blue = (const void *)event->data;
    if (blue->ecode == EVT_BLUE_GATT_ATTRIBUTE_MODIFIED) {
      on_attribute_modified((const void *)blue->data);
    }
  }
}

uint8_t port_bluenrgms_init(void)
{
  uint8_t status;
  uint8_t address_len = 0U;
  uint8_t address[6] = {0U};
  uint16_t gap_service;
  uint16_t name_handle;
  uint16_t appearance_handle;
  const uint8_t name[] = {'F', '4', '-', 'T'};

  hci_init(OnHciEvent, NULL);
  status = (uint8_t)hci_reset();
  if (status != BLE_STATUS_SUCCESS) {
    return init_status = status;
  }
  HAL_Delay(100U);

  /* Legacy check: use the static random address stored in the radio. */
  status = aci_hal_read_config_data(CONFIG_DATA_RANDOM_ADDRESS,
                                    sizeof(address), &address_len, address);
  if (status != BLE_STATUS_SUCCESS) {
    return init_status = status;
  }
  if (address_len != 6U || (address[5] & 0xc0U) != 0xc0U) {
    return init_status = BLE_STATUS_ERROR;
  }

  status = aci_gatt_init();
  if (status != BLE_STATUS_SUCCESS) {
    return init_status = status;
  }
  status = aci_gap_init_IDB05A1(GAP_PERIPHERAL_ROLE_IDB05A1, 0U,
                                sizeof(name), &gap_service,
                                &name_handle, &appearance_handle);
  if (status != BLE_STATUS_SUCCESS) {
    return init_status = status;
  }
  status = aci_gatt_update_char_value(gap_service, name_handle,
                                      0U, sizeof(name), name);
  if (status != BLE_STATUS_SUCCESS) {
    return init_status = status;
  }

  status = aci_gatt_add_serv(UUID_TYPE_128, temperature_uuid_service,
                             PRIMARY_SERVICE, SERVICE_RECORDS,
                             &service_handle);
  if (status != BLE_STATUS_SUCCESS) {
    return init_status = status;
  }
  status = aci_gatt_add_char(service_handle, UUID_TYPE_128, temperature_uuid_temp,
                             TEMP_TEMP_LEN, CHAR_PROP_READ | CHAR_PROP_NOTIFY,
                             ATTR_PERMISSION_NONE, 0U,
                             16U, CHAR_VALUE_LEN_CONSTANT, &temp_handle);
  if (status != BLE_STATUS_SUCCESS) {
    return init_status = status;
  }
  link_up = false;
  adv_pending = true;
  adv_attempted = false;
  fault = false;
  return init_status = BLE_STATUS_SUCCESS;
}

void port_bluenrgms_process(uint32_t now_ms)
{
  hci_user_evt_proc();
  if (!adv_pending || link_up || fault) {
    return;
  }
  /* Elapsed time, unsigned, as in the legacy ble_temperature.c. */
  if (adv_attempted && (uint32_t)(now_ms - adv_refused_ms) < ADV_RETRY_MS) {
    return;
  }
  adv_attempted = true;
  adv_refused_ms = now_ms;
  if (start_advertising() == BLE_STATUS_SUCCESS) {
    adv_pending = false;
  }
}

int port_ble_status(void)
{
  return init_status == BLE_STATUS_SUCCESS ? 0 : (int)init_status;
}

int port_ble_update(tsvc_char_t c, const uint8_t *value, uint8_t len)
{
  if (c != TSVC_TEMP || len != TEMP_TEMP_LEN) return -1;
  const uint16_t handle = temp_handle;
  return (int)aci_gatt_update_char_value(service_handle, handle, 0U, len,
                                         value);
}

bool port_ble_fault(void)
{
  return fault;
}
