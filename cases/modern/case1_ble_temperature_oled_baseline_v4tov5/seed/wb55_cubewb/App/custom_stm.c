/*
 * custom_stm.c - temperature service on the STM32WB55 (ACI over IPCC to the CPU2
 * stack). Replaces the BLE_Custom template file of the same name and
 * implements tsvc_port.h.
 *
 * Plaimera case case1_ble_temperature_oled_baseline_v4tov5 migrates the legacy binding
 * (f407_bluenrgms/Core/Src/port_bluenrgms.c) into this file one plan step at
 * a time. The concept-to-API mapping is in cases/modern/case1_ble_temperature_oled_baseline_v4tov5/knowledge.json.
 */
#include "common_blesvc.h"
#include "app_conf.h"      /* CFG_FAST_CONN_ADV_INTERVAL_*, CFG_BLE_ADDRESS_TYPE */
#include "custom_stm.h"
#include "tsvc_port.h"
#include "temperature_contract.h"
#include "temperature_app.h"
#include "main.h"

#include <string.h>

/* MIGRATE[ADD_GATT_SERVICE]: definitions */
/* MIGRATE[DECODE_ATTRIBUTE_MODIFIED]: definitions */
/* MIGRATE[START_ADVERTISING]: definitions */

/* MIGRATE[ADD_GATT_SERVICE]: state */
/* MIGRATE[ADD_GATT_CHAR]: state */
/* MIGRATE[START_ADVERTISING]: state */

/* MIGRATE[ROUTE_STACK_EVENTS]: event handler */

void SVCCTL_InitCustomSvc(void)
{
  /* MIGRATE[ROUTE_STACK_EVENTS]: register the event handler */
  /* MIGRATE[ADD_GATT_SERVICE]: create the service */
  /* MIGRATE[ADD_GATT_CHAR]: create the characteristics */
  /* MIGRATE[UPDATE_CHAR_VALUE]: defined initial values */
}

/* MIGRATE[START_ADVERTISING]: helpers */

void Custom_STM_Advertise(void)
{
  /* MIGRATE[START_ADVERTISING]: advertise */
}

void Custom_STM_Process(uint32_t now_ms, bool connected)
{
  /* MIGRATE[START_ADVERTISING]: retries */
  (void)now_ms;
  (void)connected;
}

int port_ble_status(void)
{
  /* MIGRATE[ADD_GATT_SERVICE]: status */
  return -1;
}

int port_ble_update(tsvc_char_t c, const uint8_t *value, uint8_t len)
{
  /* MIGRATE[UPDATE_CHAR_VALUE]: update */
  (void)c;
  (void)value;
  (void)len;
  return -1;
}

bool port_ble_fault(void)
{
  /* MIGRATE[START_ADVERTISING]: fault */
  return false;
}
