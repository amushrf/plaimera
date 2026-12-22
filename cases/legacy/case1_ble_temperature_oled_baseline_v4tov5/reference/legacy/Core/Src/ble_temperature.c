#include "ble_temperature.h"
#include "main.h"
#include "tmp125.h"
#include "hci.h"
#include "hci_le.h"
#include "hci_const.h"
#include "hci_tl.h"
#include "link_layer.h"
#include "bluenrg_gap.h"
#include "bluenrg_gap_aci.h"
#include "bluenrg_gatt_aci.h"
#include "bluenrg_gatt_server.h"
#include "bluenrg_hal_aci.h"

#include <stddef.h>
#include <string.h>

static uint16_t service_handle;
static uint16_t temperature_handle;
static uint8_t advertise_pending;
static uint32_t last_sample_ms;
static uint32_t last_advertise_ms;

volatile int16_t last_temperature_centi;
volatile uint32_t sensor_errors;
volatile uint32_t ble_errors;
volatile uint8_t last_ble_error;

/* BlueNRG takes 128-bit UUIDs least-significant byte first. */
static const uint8_t service_uuid[16] = {
  0xf0, 0xde, 0xbc, 0x9a, 0x78, 0x56, 0x34, 0x12,
  0x78, 0x56, 0x34, 0x12, 0x78, 0x56, 0x34, 0x12
};
static const uint8_t temperature_uuid[16] = {
  0xf1, 0xde, 0xbc, 0x9a, 0x78, 0x56, 0x34, 0x12,
  0x78, 0x56, 0x34, 0x12, 0x78, 0x56, 0x34, 0x12
};

static uint8_t PublishTemperature(int16_t centi)
{
  uint16_t bits = (uint16_t)centi;
  uint8_t value[2] = {(uint8_t)bits, (uint8_t)(bits >> 8)};
  return aci_gatt_update_char_value(service_handle, temperature_handle,
                                    0U, sizeof(value), value);
}

static uint8_t StartAdvertising(void)
{
  const char name[] = {
    AD_TYPE_COMPLETE_LOCAL_NAME, 'F', '4', '-', 'T'
  };
  uint8_t services[17] = {AD_TYPE_128_BIT_SERV_UUID_CMPLT_LIST};
  memcpy(&services[1], service_uuid, sizeof(service_uuid));
  return aci_gap_set_discoverable(ADV_IND, 0x00a0, 0x00f0,
                                  STATIC_RANDOM_ADDR, NO_WHITE_LIST_USE,
                                  sizeof(name), name,
                                  sizeof(services), services, 0U, 0U);
}

static void OnHciEvent(void *data)
{
  hci_uart_pckt *packet = data;
  if (packet == NULL || packet->type != HCI_EVENT_PKT) {
    return;
  }
  hci_event_pckt *event = (void *)packet->data;
  if (event->evt == EVT_DISCONN_COMPLETE) {
    advertise_pending = 1U;
  } else if (event->evt == EVT_LE_META_EVENT) {
    evt_le_meta_event *meta = (void *)event->data;
    if (meta->subevent == EVT_LE_CONN_COMPLETE) {
      evt_le_connection_complete *connection = (void *)meta->data;
      advertise_pending = connection->status != BLE_STATUS_SUCCESS;
    }
  }
  /* Issue new ACI commands from Process(), outside this callback. */
}

uint8_t BLE_Temperature_Init(int16_t initial_centi)
{
  uint8_t status;
  uint8_t address_len = 0U;
  uint8_t address[6] = {0U};
  uint16_t gap_service;
  uint16_t name_handle;
  uint16_t appearance_handle;
  uint8_t name[] = {'F', '4', '-', 'T'};

  hci_init(OnHciEvent, NULL);
  status = hci_reset();
  if (status != BLE_STATUS_SUCCESS) {
    return status;
  }
  HAL_Delay(100U);

  /* Use the static random address already supplied by the radio. */
  status = aci_hal_read_config_data(CONFIG_DATA_RANDOM_ADDRESS,
                                    sizeof(address), &address_len, address);
  if (status != BLE_STATUS_SUCCESS) {
    return status;
  }
  if (address_len != 6U || (address[5] & 0xc0U) != 0xc0U) {
    return BLE_STATUS_ERROR;
  }

  status = aci_gatt_init();
  if (status != BLE_STATUS_SUCCESS) {
    return status;
  }
  status = aci_gap_init_IDB05A1(GAP_PERIPHERAL_ROLE_IDB05A1, 0U,
                                sizeof(name), &gap_service,
                                &name_handle, &appearance_handle);
  if (status != BLE_STATUS_SUCCESS) {
    return status;
  }
  status = aci_gatt_update_char_value(gap_service, name_handle,
                                      0U, sizeof(name), name);
  if (status != BLE_STATUS_SUCCESS) {
    return status;
  }

  /* Service, characteristic declaration, value, and CCCD. */
  status = aci_gatt_add_serv(UUID_TYPE_128, service_uuid,
                             PRIMARY_SERVICE, 4U, &service_handle);
  if (status != BLE_STATUS_SUCCESS) {
    return status;
  }
  status = aci_gatt_add_char(service_handle, UUID_TYPE_128, temperature_uuid,
                             2U, CHAR_PROP_READ | CHAR_PROP_NOTIFY,
                             ATTR_PERMISSION_NONE, GATT_DONT_NOTIFY_EVENTS,
                             16U, CHAR_VALUE_LEN_CONSTANT,
                             &temperature_handle);
  if (status != BLE_STATUS_SUCCESS) {
    return status;
  }

  status = PublishTemperature(initial_centi);
  if (status != BLE_STATUS_SUCCESS) {
    return status;
  }
  last_temperature_centi = initial_centi;
  last_sample_ms = HAL_GetTick();
  last_advertise_ms = HAL_GetTick() - 1000U;
  advertise_pending = 1U;
  return BLE_STATUS_SUCCESS;
}

void BLE_Temperature_Process(void)
{
  hci_user_evt_proc();
  uint32_t now = HAL_GetTick();

  if (advertise_pending && (uint32_t)(now - last_advertise_ms) >= 1000U) {
    last_advertise_ms = now;
    uint8_t status = StartAdvertising();
    last_ble_error = status;
    if (status == BLE_STATUS_SUCCESS) {
      advertise_pending = 0U;
    } else {
      ++ble_errors;
    }
  }

  if ((uint32_t)(now - last_sample_ms) < 1000U) {
    return;
  }
  last_sample_ms = now;

  int16_t centi;
  if (TMP125_ReadCenti(&centi) != HAL_OK) {
    ++sensor_errors;
    return;
  }

  last_temperature_centi = centi;
  last_ble_error = PublishTemperature(centi);
  if (last_ble_error != BLE_STATUS_SUCCESS) {
    ++ble_errors;
  }
}
