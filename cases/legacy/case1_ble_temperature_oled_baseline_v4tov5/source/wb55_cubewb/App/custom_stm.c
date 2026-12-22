/*
 * custom_stm.c - temperature service on the STM32WB55 (ACI over IPCC to the CPU2
 * stack). Replaces the BLE_Custom template file of the same name and
 * implements tsvc_port.h.
 *
 * Plaimera case case1_ble_temperature_oled_baseline_v4tov5 migrates the legacy binding
 * (f407_bluenrgms/Core/Src/port_bluenrgms.c) into this file one plan step at
 * a time. The concept-to-API mapping is in cases/legacy/case1_ble_temperature_oled_baseline_v4tov5/knowledge.json.
 */
#include "common_blesvc.h"
#include "app_conf.h"      /* CFG_FAST_CONN_ADV_INTERVAL_*, CFG_BLE_ADDRESS_TYPE */
#include "custom_stm.h"
#include "tsvc_port.h"
#include "temperature_contract.h"
#include "temperature_app.h"
#include "main.h"

#include <string.h>

#define SERVICE_RECORDS   4u      /* service, declaration, value, CCCD */
#define CCCD_OFFSET       2u      /* declaration, value, then CCCD */
#define ADV_RETRY_MS      1000u

static tBleStatus init_status = BLE_STATUS_FAILED;
static uint16_t service_handle;
static uint16_t temp_handle;

static bool adv_pending;           /* last request refused: retry later */
static uint32_t adv_refused_ms;
static uint32_t clock_ms;          /* last tick time seen by Custom_STM_Process */
static bool adv_attempted;

static const uint8_t adv_name[] = {
  AD_TYPE_COMPLETE_LOCAL_NAME, 'W', 'B', '-', 'T'
};

/* Stack events for this service arrive here through the template's
 * SVCCTL dispatcher (legacy: the hci_init() user callback). */
static SVCCTL_EvtAckStatus_t Custom_STM_Event_Handler(void *Event)
{
  hci_event_pckt *event_pckt = (hci_event_pckt *)(((hci_uart_pckt *)Event)->data);
  if (event_pckt->evt != HCI_VENDOR_SPECIFIC_DEBUG_EVT_CODE) {
    return SVCCTL_EvtNotAck;
  }
  evt_blecore_aci *blecore_evt = (evt_blecore_aci *)event_pckt->data;
  if (blecore_evt->ecode != ACI_GATT_ATTRIBUTE_MODIFIED_VSEVT_CODE) {
    return SVCCTL_EvtNotAck;
  }
  /* CubeWB layout {conn, attr, offset, len16, data}; the BlueNRG-MS event
   * had {conn, attr, len8, offset, data}. */
  aci_gatt_attribute_modified_event_rp0 *m =
      (aci_gatt_attribute_modified_event_rp0 *)blecore_evt->data;
  if (m->Attr_Data_Length < 1u) {
    return SVCCTL_EvtNotAck;
  }
  const bool notify = (m->Attr_Data[0] & COMSVC_Notification) != 0u;
  if (m->Attr_Handle == (uint16_t)(temp_handle + CCCD_OFFSET)) {
    tsvc_on_cccd(TSVC_TEMP, notify);
    return SVCCTL_EvtAckFlowEnable;
  }
  return SVCCTL_EvtNotAck;
}

void SVCCTL_InitCustomSvc(void)
{
  SVCCTL_RegisterSvcHandler(Custom_STM_Event_Handler);
  Service_UUID_t service_uuid;
  memcpy(service_uuid.Service_UUID_128, temperature_uuid_service, 16);
  init_status = aci_gatt_add_service(UUID_TYPE_128, &service_uuid,
                                     PRIMARY_SERVICE, SERVICE_RECORDS,
                                     &service_handle);
  if (init_status != BLE_STATUS_SUCCESS) {
    return;
  }
  Char_UUID_t char_uuid;
  memcpy(char_uuid.Char_UUID_128, temperature_uuid_temp, 16);
  init_status = aci_gatt_add_char(service_handle, UUID_TYPE_128, &char_uuid,
                                  TEMP_TEMP_LEN, CHAR_PROP_READ | CHAR_PROP_NOTIFY,
                                  ATTR_PERMISSION_NONE, GATT_NOTIFY_ATTRIBUTE_WRITE,
                                  0x10, CHAR_VALUE_LEN_CONSTANT, &temp_handle);
  if (init_status != BLE_STATUS_SUCCESS) {
    return;
  }

  /* The application publishes the initial TEMP before advertising. */
}

static tBleStatus start_advertising(void)
{
  uint8_t services[17] = {AD_TYPE_128_BIT_SERV_UUID_CMPLT_LIST};
  memcpy(&services[1], temperature_uuid_service, 16);
  (void)aci_gap_set_non_discoverable();   /* stop the template's advertising */
  return aci_gap_set_discoverable(ADV_IND,
                                  CFG_FAST_CONN_ADV_INTERVAL_MIN,
                                  CFG_FAST_CONN_ADV_INTERVAL_MAX,
                                  CFG_BLE_ADDRESS_TYPE, NO_WHITE_LIST_USE,
                                  sizeof(adv_name), adv_name,
                                  sizeof(services), services, 0u, 0u);
}

static void try_advertising(uint32_t now_ms)
{
  adv_attempted = true;
  adv_refused_ms = now_ms;
  if (start_advertising() == BLE_STATUS_SUCCESS) {
    adv_pending = false;
    return;
  }
  adv_pending = true;
  adv_refused_ms = now_ms;

}

void Custom_STM_Advertise(void)
{
  /* Called from app_ble.c right after the template's Adv_Request(), at init
   * and after every disconnection (integration_edits.json). */
  (void)aci_gap_set_non_discoverable();
  if (init_status != BLE_STATUS_SUCCESS || !temperature_ready()) {
    adv_pending = false;
    return;
  }
  adv_pending = true;
  if (!adv_attempted || (uint32_t)(HAL_GetTick()-adv_refused_ms) >= ADV_RETRY_MS)
    try_advertising(HAL_GetTick());
}

void Custom_STM_Process(uint32_t now_ms, bool connected)
{
  clock_ms = now_ms;
  if (connected) {
    adv_pending = false;   /* the stack stops advertising on connection */
    return;
  }
  /* Elapsed time, unsigned, as in the legacy ble_temperature.c. */
  if (adv_pending &&
      (uint32_t)(now_ms - adv_refused_ms) >= ADV_RETRY_MS) {
    try_advertising(now_ms);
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
  return (int)aci_gatt_update_char_value(service_handle, handle, 0u, len, value);
}

bool port_ble_fault(void)
{
  return false;
}
