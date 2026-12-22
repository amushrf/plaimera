#!/usr/bin/env python3
"""Write the seed, the recorded patches and the reference result of case case1_ble_temperature_oled_baseline_v4tov5.

The seed is the WB55 binding before migration: the two template service files
with every entry point present and empty, each gap marked MIGRATE[CONCEPT].
Each recorded patch fills the gaps of one plan step. Two steps also have a
wrong first attempt, so the demonstration exercises repair:

  DECODE_ATTRIBUTE_MODIFIED  attempt 1 reads the event with the BlueNRG-MS
                             field order (rename-only port); host check fails
  APP_TICK                   attempt 1 runs the application in the timer
                             interrupt; the static context rule fails

The patches were written by the package author to demonstrate Plaimera's
control flow. They are not language-model output, and a run that uses them
measures nothing about a model.

Running this script rewrites:
  seed/wb55_cubewb/App/{custom_stm.c, custom_app.c, integration_edits.json}
  model/recorded_patches.json
  ../source/wb55_cubewb/App/{custom_stm.c, custom_app.c, integration_edits.json}
so that the reference binding is, by construction, the seed plus the patches.
"""
import json
import pathlib

HERE = pathlib.Path(__file__).resolve().parent
CASE = HERE.parent
FIRMWARE = CASE / "source"
APP = "wb55_cubewb/App"
STM = f"{APP}/custom_stm.c"
APPC = f"{APP}/custom_app.c"
EDITS = f"{APP}/integration_edits.json"

# ---- seed ---------------------------------------------------------------------

SEED_STM = """\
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
"""

SEED_APP = """\
/*
 * custom_app.c - continuous temperature publisher on the NUCLEO-WB55RG (target).
 *
 * The CubeWB template already owns CPU2 start-up, the IPCC mailbox, SHCI,
 * the HCI event task and advertising restarts. This file starts the
 * continuous acquisition and forwards connection events to the service.
 */
#include "main.h"
#include "app_common.h"
#include "stm32_seq.h"
#include "hw_if.h"
#include "custom_app.h"
#include "custom_stm.h"
#include "board_wb55.h"
#include "tsvc_port.h"
#include "temperature_app.h"

/* MIGRATE[APP_TICK]: configuration and tick */

void Custom_APP_Init(void)
{
  board_wb55_init();
  /* MIGRATE[APP_TICK]: start the application */
}

void Custom_APP_Notification(Custom_App_ConnHandle_Not_evt_t *pNotification)
{
  /* MIGRATE[ROUTE_STACK_EVENTS]: forward connection events */
  (void)pNotification;
}

/* Template button hook; continuous telemetry needs no start button. */
void SW1_Button_Action(void)
{

}

void SW2_Button_Action(void)
{
  /* Not used by temperature telemetry; app_ble.c gives SW2 its own template action. */
}
"""

SEED_EDITS = {
    "comment": "Lines inserted after USER CODE anchors of the pinned BLE_Custom template "
               "(STM32CubeWB 7c5aa7dc). Each anchor must occur exactly once in its file.",
    "edits": [],
}


def marker(concept: str, what: str, indent: str = "") -> str:
    return f"{indent}/* MIGRATE[{concept}]: {what} */"


# ---- fragments ------------------------------------------------------------------

SERVICE_DEFS = "#define SERVICE_RECORDS   4u      /* service, declaration, value, CCCD */"
SERVICE_STATE = """\
static tBleStatus init_status = BLE_STATUS_FAILED;
static uint16_t service_handle;"""
SERVICE_CREATE = """\
  Service_UUID_t service_uuid;
  memcpy(service_uuid.Service_UUID_128, temperature_uuid_service, 16);
  init_status = aci_gatt_add_service(UUID_TYPE_128, &service_uuid,
                                     PRIMARY_SERVICE, SERVICE_RECORDS,
                                     &service_handle);
  if (init_status != BLE_STATUS_SUCCESS) {
    return;
  }"""
SERVICE_STATUS = "  return init_status == BLE_STATUS_SUCCESS ? 0 : (int)init_status;"
SERVICE_STATUS_OLD = marker("ADD_GATT_SERVICE", "status", "  ") + "\n  return -1;"

CHAR_STATE = """\
static uint16_t temp_handle;"""
CHAR_CREATE = """\
  Char_UUID_t char_uuid;
  memcpy(char_uuid.Char_UUID_128, temperature_uuid_temp, 16);
  init_status = aci_gatt_add_char(service_handle, UUID_TYPE_128, &char_uuid,
                                  TEMP_TEMP_LEN, CHAR_PROP_READ | CHAR_PROP_NOTIFY,
                                  ATTR_PERMISSION_NONE, GATT_NOTIFY_ATTRIBUTE_WRITE,
                                  0x10, CHAR_VALUE_LEN_CONSTANT, &temp_handle);
  if (init_status != BLE_STATUS_SUCCESS) {
    return;
  }
"""

UPDATE_INITIAL = "  /* The application publishes the initial TEMP before advertising. */"
UPDATE_OLD = marker("UPDATE_CHAR_VALUE", "update", "  ") + """
  (void)c;
  (void)value;
  (void)len;
  return -1;"""
UPDATE_NEW = """\
  if (c != TSVC_TEMP || len != TEMP_TEMP_LEN) return -1;
  const uint16_t handle = temp_handle;
  return (int)aci_gatt_update_char_value(service_handle, handle, 0u, len, value);"""

ROUTE_HANDLER = """\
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
  /* MIGRATE[DECODE_ATTRIBUTE_MODIFIED]: CCCD writes */
  return SVCCTL_EvtNotAck;
}"""
ROUTE_REGISTER = "  SVCCTL_RegisterSvcHandler(Custom_STM_Event_Handler);"
ROUTE_APP_OLD = marker("ROUTE_STACK_EVENTS", "forward connection events", "  ") + \
    "\n  (void)pNotification;"
ROUTE_APP_NEW = """\
  if (pNotification == NULL) {
    return;
  }
  tsvc_on_link(pNotification->Custom_Evt_Opcode == CUSTOM_CONN_HANDLE_EVT);"""

DECODE_DEFS = "#define CCCD_OFFSET       2u      /* declaration, value, then CCCD */"
DECODE_OLD = marker("DECODE_ATTRIBUTE_MODIFIED", "CCCD writes", "  ") + \
    "\n  return SVCCTL_EvtNotAck;"
DECODE_RIGHT = """\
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
  return SVCCTL_EvtNotAck;"""
DECODE_WRONG = """\
  /* Same fields as the legacy evt_gatt_attr_modified_IDB05A1. */
  typedef struct __attribute__((packed))
  {
    uint16_t conn_handle;
    uint16_t attr_handle;
    uint8_t data_length;
    uint16_t offset;
    uint8_t att_data[1];
  } attr_modified_t;
  const attr_modified_t *m = (const attr_modified_t *)blecore_evt->data;
  if (m->data_length < 1u) {
    return SVCCTL_EvtNotAck;
  }
  const bool notify = (m->att_data[0] & COMSVC_Notification) != 0u;
  if (m->attr_handle == (uint16_t)(temp_handle + CCCD_OFFSET)) {
    tsvc_on_cccd(TSVC_TEMP, notify);
    return SVCCTL_EvtAckFlowEnable;
  }
  return SVCCTL_EvtNotAck;"""

ADV_DEFS = "#define ADV_RETRY_MS      1000u"
ADV_STATE = """
static bool adv_pending;           /* last request refused: retry later */
static uint32_t adv_refused_ms;
static uint32_t clock_ms;          /* last tick time seen by Custom_STM_Process */
static bool adv_attempted;

static const uint8_t adv_name[] = {
  AD_TYPE_COMPLETE_LOCAL_NAME, 'W', 'B', '-', 'T'
};"""
ADV_HELPERS = """\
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

}"""
ADV_ADVERTISE = """\
  /* Called from app_ble.c right after the template's Adv_Request(), at init
   * and after every disconnection (integration_edits.json). */
  (void)aci_gap_set_non_discoverable();
  if (init_status != BLE_STATUS_SUCCESS || !temperature_ready()) {
    adv_pending = false;
    return;
  }
  adv_pending = true;
  if (!adv_attempted || (uint32_t)(HAL_GetTick()-adv_refused_ms) >= ADV_RETRY_MS)
    try_advertising(HAL_GetTick());"""
ADV_PROCESS_OLD = marker("START_ADVERTISING", "retries", "  ") + """
  (void)now_ms;
  (void)connected;"""
ADV_PROCESS_NEW = """\
  clock_ms = now_ms;
  if (connected) {
    adv_pending = false;   /* the stack stops advertising on connection */
    return;
  }
  /* Elapsed time, unsigned, as in the legacy ble_temperature.c. */
  if (adv_pending &&
      (uint32_t)(now_ms - adv_refused_ms) >= ADV_RETRY_MS) {
    try_advertising(now_ms);
  }"""
ADV_FAULT_OLD = marker("START_ADVERTISING", "fault", "  ") + "\n  return false;"
ADV_FAULT_NEW = "  return false;"
ADV_EDITS = [
    {"file": "STM32_WPAN/App/app_ble.c", "anchor": "/* USER CODE BEGIN Includes */",
     "text": "#include \"custom_stm.h\"   /* temperature: advertising hook */"},
    {"file": "STM32_WPAN/App/app_ble.c", "anchor": "/* USER CODE BEGIN APP_BLE_Init_2 */",
     "text": "  Custom_STM_Advertise();   /* temperature: name and 128-bit service UUID */"},
    {"file": "STM32_WPAN/App/app_ble.c", "anchor": "/* USER CODE BEGIN EVT_DISCONN_COMPLETE */",
     "text": "      Custom_STM_Advertise();   /* temperature: same data after every disconnect */"},
]
TASK_EDIT = {"file": "Core/Inc/app_conf.h",
             "anchor": "/* USER CODE BEGIN CFG_Task_Id_With_HCI_Cmd_t */",
             "text": "  CFG_TASK_TEMPERATURE_TICK_ID,   /* temperature: 100 ms application tick, sends ACI */"}

TICK_HEAD_COMMON = """\
#if defined(TEMP_VARIANT_LIVE)
#define TEMP_CONFIG temperature_config_live
#else
#define TEMP_CONFIG temperature_config_fixture
#endif

#define TICK_MS            100u
#define TICK_TIMEOUT       ((TICK_MS * 1000u) / CFG_TS_TICK_VAL)

static uint8_t tick_timer_id;
static volatile uint32_t tick_ms;   /* application time: 100 ms x ticks */
static uint8_t app_ready;
"""
TICK_HEAD_RIGHT = TICK_HEAD_COMMON + """
/* Timer server callback, run from the RTC wake-up interrupt: only schedules
 * the tick task. */
static void tick_isr(void)
{
  tick_ms = HAL_GetTick();
  UTIL_SEQ_SetTask(1u << CFG_TASK_TEMPERATURE_TICK_ID, CFG_SCH_PRIO_0);
}

/* Sequencer task: the application and every ACI command it causes run here
 * (CFG_TASK_TEMPERATURE_TICK_ID is listed in CFG_Task_Id_With_HCI_Cmd_t). */
static void tick_task(void)
{
  const uint32_t now = HAL_GetTick();
  Custom_STM_Process(now, tsvc_connected());
  temperature_step(now);
}"""
TICK_HEAD_WRONG = TICK_HEAD_COMMON + """
/* Timer server callback: run the application every 100 ms. */
static void tick_isr(void)
{
  tick_ms = HAL_GetTick();
  Custom_STM_Process(tick_ms, tsvc_connected());
  temperature_step(tick_ms);
}"""
TICK_START_RIGHT = """\
  if (port_ble_status() != 0) {
    board_led_fault(true);   /* GATT database refused: stay silent */
    return;
  }
  if (!temperature_init(&TEMP_CONFIG, HAL_GetTick())) {
    board_led_fault(true);
    return;
  }
  UTIL_SEQ_RegTask(1u << CFG_TASK_TEMPERATURE_TICK_ID, UTIL_SEQ_RFU, tick_task);
  if (HW_TS_Create(CFG_TIM_PROC_ID_ISR, &tick_timer_id, hw_ts_Repeated,
                   tick_isr) != hw_ts_Successful) {
    board_led_fault(true);
    return;
  }
  HW_TS_Start(tick_timer_id, TICK_TIMEOUT);
  app_ready = 1u;"""
TICK_START_WRONG = """\
  if (port_ble_status() != 0) {
    board_led_fault(true);   /* GATT database refused: stay silent */
    return;
  }
  if (!temperature_init(&TEMP_CONFIG, HAL_GetTick())) {
    board_led_fault(true);
    return;
  }
  if (HW_TS_Create(CFG_TIM_PROC_ID_ISR, &tick_timer_id, hw_ts_Repeated,
                   tick_isr) != hw_ts_Successful) {
    board_led_fault(true);
    return;
  }
  HW_TS_Start(tick_timer_id, TICK_TIMEOUT);
  app_ready = 1u;"""
TICK_GUARD_OLD = "  if (pNotification == NULL) {"
TICK_GUARD_NEW = "  if (pNotification == NULL || app_ready == 0u) {"


def rep(path: str, old: str, new: str) -> dict:
    return {"file": path, "op": "replace", "old": old, "new": new}


def append(path: str, key: str, value: dict) -> dict:
    return {"file": path, "op": "json_append", "key": key, "value": value}


DOC_WB = "doc:STM32CubeWB:"
DOC_BN = "doc:X-CUBE-BLE1:"

PATCHES = [
    {"step": "OBL:CPU2_BRINGUP", "attempt": 1, "edits": [],
     "rationale": "No CPU1 change. The pinned BLE_Custom template already starts CPU2 and "
                  "calls SHCI_C2_BLE_Init before SVCCTL_Init and Custom_APP_Init.",
     "citations": ["obligation:CPU2_BRINGUP",
                   DOC_WB + "Projects/P-NUCLEO-WB55.Nucleo/Applications/BLE/BLE_Custom/"
                            "STM32_WPAN/App/app_ble.c:315"]},
    {"step": "OBL:MAILBOX_IN_SHARED_RAM", "attempt": 1, "edits": [],
     "rationale": "No CPU1 change. The template linker script places MAPPING_TABLE, MB_MEM1 "
                  "and MB_MEM2 in RAM_SHARED; BUILD checks the map file of every candidate.",
     "citations": ["obligation:MAILBOX_IN_SHARED_RAM",
                   DOC_WB + "Projects/P-NUCLEO-WB55.Nucleo/Applications/BLE/BLE_Custom/"
                            "STM32CubeIDE/STM32WB55RGVX_FLASH.ld:172"]},
    {"step": "OBL:ACI_TASK_LIST", "attempt": 1,
     "edits": [append(EDITS, "edits", TASK_EDIT)],
     "rationale": "The temperature tick task will send ACI commands (value updates, advertising), so "
                  "its ID joins CFG_Task_Id_With_HCI_Cmd_t through the USER CODE block.",
     "citations": ["obligation:ACI_TASK_LIST",
                   DOC_WB + "Projects/P-NUCLEO-WB55.Nucleo/Applications/BLE/BLE_Custom/"
                            "Core/Inc/app_conf.h:674"]},
    {"step": "MAP:STACK_BRINGUP", "attempt": 1, "edits": [],
     "rationale": "ADAPT: the legacy binding reset the BlueNRG-MS and initialized GATT and GAP "
                  "itself (hci_reset, aci_gatt_init, aci_gap_init_IDB05A1). In CubeWB the "
                  "template's Ble_Hci_Gap_Gatt_Init does this on CPU1 before SVCCTL_Init, so "
                  "the temperature files call no initialization command.",
     "citations": ["concept:STACK_BRINGUP", "binding:WB55:STACK_BRINGUP",
                   DOC_WB + "Projects/P-NUCLEO-WB55.Nucleo/Applications/BLE/BLE_Custom/"
                            "STM32_WPAN/App/app_ble.c:330"]},
    {"step": "MAP:SEND_COMMAND_AWAIT_COMPLETE", "attempt": 1, "edits": [],
     "rationale": "ADAPT: the CubeWB transport (hci_tl_if.c over IPCC) replaces the X-CUBE-BLE1 "
                  "SPI transport underneath the same ACI calls; the application keeps calling "
                  "aci_* functions and no SPI code moves to the target.",
     "citations": ["concept:SEND_COMMAND_AWAIT_COMPLETE",
                   "binding:WB55:SEND_COMMAND_AWAIT_COMPLETE",
                   "binding:F407_BNRG:SEND_COMMAND_AWAIT_COMPLETE"]},
    {"step": "MAP:ADD_GATT_SERVICE", "attempt": 1,
     "edits": [rep(STM, marker("ADD_GATT_SERVICE", "definitions"), SERVICE_DEFS),
               rep(STM, marker("ADD_GATT_SERVICE", "state"), SERVICE_STATE),
               rep(STM, marker("ADD_GATT_SERVICE", "create the service", "  "), SERVICE_CREATE),
               rep(STM, SERVICE_STATUS_OLD, SERVICE_STATUS)],
     "rationale": "TRANSLATE aci_gatt_add_serv(uint8_t *uuid) to aci_gatt_add_service("
                  "Service_UUID_t *): same UUID bytes (LSB first) and 4 attribute records, "
                  "passed through the union type the CubeWB header declares.",
     "citations": ["concept:ADD_GATT_SERVICE", "binding:WB55:ADD_GATT_SERVICE",
                   DOC_WB + "Middlewares/ST/STM32_WPAN/ble/core/auto/ble_gatt_aci.h:65"]},
    {"step": "MAP:ADD_GATT_CHAR", "attempt": 1,
     "edits": [rep(STM, marker("ADD_GATT_CHAR", "state"), CHAR_STATE),
               rep(STM, marker("ADD_GATT_CHAR", "create the characteristics", "  "),
                   CHAR_CREATE)],
     "rationale": "TRANSLATE the aci_gatt_add_char call: the UUID moves into Char_UUID_t; "
                  "length, Read|Notify, no permissions, GATT_NOTIFY_ATTRIBUTE_WRITE and the "
                  "16-byte key size stay as in the legacy binding.",
     "citations": ["concept:ADD_GATT_CHAR", "binding:WB55:ADD_GATT_CHAR",
                   DOC_WB + "Middlewares/ST/STM32_WPAN/ble/core/auto/ble_gatt_aci.h:165"]},
    {"step": "MAP:UPDATE_CHAR_VALUE", "attempt": 1,
     "edits": [rep(STM, marker("UPDATE_CHAR_VALUE", "defined initial values", "  "),
                   UPDATE_INITIAL),
               rep(STM, UPDATE_OLD, UPDATE_NEW)],
     "rationale": "TRANSLATE: aci_gatt_update_char_value keeps its name and arguments in "
                  "CubeWB; port_ble_update maps TEMP to its handle.",
     "citations": ["concept:UPDATE_CHAR_VALUE", "binding:WB55:UPDATE_CHAR_VALUE",
                   DOC_WB + "Middlewares/ST/STM32_WPAN/ble/core/auto/ble_gatt_aci.h:289"]},
    {"step": "MAP:ROUTE_STACK_EVENTS", "attempt": 1,
     "edits": [rep(STM, marker("ROUTE_STACK_EVENTS", "event handler"), ROUTE_HANDLER),
               rep(STM, marker("ROUTE_STACK_EVENTS", "register the event handler", "  "),
                   ROUTE_REGISTER),
               rep(APPC, ROUTE_APP_OLD, ROUTE_APP_NEW)],
     "rationale": "ADAPT: the hci_init() user callback becomes a handler registered with "
                  "SVCCTL_RegisterSvcHandler; connection and disconnection come through "
                  "Custom_APP_Notification from the template's SVCCTL_App_Notification.",
     "citations": ["concept:ROUTE_STACK_EVENTS", "binding:WB55:ROUTE_STACK_EVENTS",
                   DOC_WB + "Middlewares/ST/STM32_WPAN/ble/svc/Inc/svc_ctl.h:89"]},
    {"step": "MAP:DECODE_ATTRIBUTE_MODIFIED", "attempt": 1,
     "edits": [rep(STM, marker("DECODE_ATTRIBUTE_MODIFIED", "definitions"), DECODE_DEFS),
               rep(STM, DECODE_OLD, DECODE_WRONG)],
     "rationale": "TRANSLATE the attribute-modified event with the legacy field names.",
     "citations": ["concept:DECODE_ATTRIBUTE_MODIFIED",
                   "binding:F407_BNRG:DECODE_ATTRIBUTE_MODIFIED"]},
    {"step": "MAP:DECODE_ATTRIBUTE_MODIFIED", "attempt": 2,
     "edits": [rep(STM, marker("DECODE_ATTRIBUTE_MODIFIED", "definitions"), DECODE_DEFS),
               rep(STM, DECODE_OLD, DECODE_RIGHT)],
     "rationale": "Repair: the cccd host check saw no subscription because the CubeWB event "
                  "orders its fields {conn, attr, offset, len16, data}, not the legacy "
                  "{conn, attr, len8, offset, data}. Decode with the CubeWB type "
                  "aci_gatt_attribute_modified_event_rp0.",
     "citations": ["concept:DECODE_ATTRIBUTE_MODIFIED", "binding:WB55:DECODE_ATTRIBUTE_MODIFIED",
                   DOC_WB + "Middlewares/ST/STM32_WPAN/ble/core/auto/ble_types.h:3207"]},
    {"step": "MAP:START_ADVERTISING", "attempt": 1,
     "edits": [rep(STM, marker("START_ADVERTISING", "definitions"), ADV_DEFS),
               rep(STM, marker("START_ADVERTISING", "state"), ADV_STATE),
               rep(STM, marker("START_ADVERTISING", "helpers"), ADV_HELPERS),
               rep(STM, marker("START_ADVERTISING", "advertise", "  "), ADV_ADVERTISE),
               rep(STM, ADV_PROCESS_OLD, ADV_PROCESS_NEW),
               rep(STM, ADV_FAULT_OLD, ADV_FAULT_NEW)]
              + [append(EDITS, "edits", e) for e in ADV_EDITS],
     "rationale": "ADAPT: the legacy main loop restarted advertising itself; in CubeWB the "
                  "template's Adv_Request runs first, so USER CODE hooks call "
                  "Custom_STM_Advertise afterwards with the temperature name and service UUID. "
                  "Refusals retry once per second, retries continue indefinitely.",
     "citations": ["concept:START_ADVERTISING", "binding:WB55:START_ADVERTISING",
                   DOC_WB + "Middlewares/ST/STM32_WPAN/ble/core/auto/ble_gap_aci.h:216"]},
    {"step": "MAP:APP_TICK", "attempt": 1,
     "edits": [rep(APPC, marker("APP_TICK", "configuration and tick"), TICK_HEAD_WRONG),
               rep(APPC, marker("APP_TICK", "start the application", "  "), TICK_START_WRONG),
               rep(APPC, TICK_GUARD_OLD, TICK_GUARD_NEW)],
     "rationale": "ADAPT the main loop to the timer server: a 100 ms repeated timer runs "
                  "the application.",
     "citations": ["concept:APP_TICK", "binding:WB55:APP_TICK"]},
    {"step": "MAP:APP_TICK", "attempt": 2,
     "edits": [rep(APPC, marker("APP_TICK", "configuration and tick"), TICK_HEAD_RIGHT),
               rep(APPC, marker("APP_TICK", "start the application", "  "), TICK_START_RIGHT),
               rep(APPC, TICK_GUARD_OLD, TICK_GUARD_NEW)],
     "rationale": "Repair: STATIC found ACI commands reachable from tick_isr, a timer-server "
                  "callback that runs in the RTC wake-up interrupt. The timer now only "
                  "schedules a sequencer task, CFG_TASK_TEMPERATURE_TICK_ID, which is listed for ACI "
                  "use, and the application runs in that task.",
     "citations": ["concept:APP_TICK", "binding:WB55:APP_TICK", "obligation:ACI_TASK_LIST",
                   DOC_WB + "Projects/P-NUCLEO-WB55.Nucleo/Applications/BLE/BLE_Custom/"
                            "Core/Src/hw_timerserver.c:885"]},
]


def apply(files: dict, patch: dict) -> dict:
    out = dict(files)
    for e in patch["edits"]:
        if e["op"] == "replace":
            text = out[e["file"]]
            assert text.count(e["old"]) == 1, (patch["step"], e["old"][:60])
            out[e["file"]] = text.replace(e["old"], e["new"], 1)
        else:
            data = json.loads(out[e["file"]])
            data[e["key"]].append(e["value"])
            out[e["file"]] = json.dumps(data, indent=2) + "\n"
    return out


def main() -> None:
    seed = {STM: SEED_STM, APPC: SEED_APP, EDITS: json.dumps(SEED_EDITS, indent=2) + "\n"}
    final = seed
    seen = set()
    for p in PATCHES:
        last = max(q["attempt"] for q in PATCHES if q["step"] == p["step"])
        if p["attempt"] == last:   # the accepted attempt of each step
            final = apply(final, p)
            seen.add(p["step"])
    for name, text in final.items():
        assert "MIGRATE[" not in text, f"unfilled gap in {name}"
    for rel, text in seed.items():
        dst = CASE / "seed" / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(text)
    for rel, text in final.items():
        (FIRMWARE / rel).write_text(text)
    model = {
        "model": {"kind": "recorded", "id": "recorded-case1_ble_temperature_oled_baseline_v4tov5-1",
                  "note": "Patches written by the package author to demonstrate the "
                          "migration loop; not language-model output."},
        "patch_format": "edits: replace (old text must occur exactly once in the current "
                        "base) or json_append (append value to the list at key)",
        "patches": PATCHES,
    }
    (HERE / "recorded_patches.json").write_text(json.dumps(model, indent=2) + "\n")
    print(f"{len(PATCHES)} patches for {len(seen)} steps; reference written to {FIRMWARE}")


if __name__ == "__main__":
    main()
