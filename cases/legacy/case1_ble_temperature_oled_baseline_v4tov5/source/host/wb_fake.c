/*
 * wb_fake.c - STM32WB CPU1-side dialect over fake_stack (host only), plus a
 * model of the parts of the CubeWB BLE_Custom template that call into the
 * TDM files: SVCCTL_Init, APP_BLE_Init order, SVCCTL_App_Notification on
 * connect and disconnect (with the template's own Adv_Request), the
 * sequencer and the timer server.
 *
 * The template is allowed to issue ACI commands from its HCI event task, so
 * "dispatch" context is legal here; interrupt context is not.
 */
#include "fake_stack.h"
#include "wb_stub.h"
#include "wb_fake.h"
#include "custom_app.h"
#include "custom_stm.h"

#include <stddef.h>
#include <stdio.h>
#include <string.h>

#define QLEN 16u
#define PKT_MAX 64u
#define MAX_TASKS 32u

static SVC_CTL_p_EvtHandler_t svc_handler;
static bool hook_init = true;
static bool hook_disconn = true;
static void (*tasks[MAX_TASKS])(void);
static uint32_t pending_tasks;
static HW_TS_pTimerCb_t timer_cb;
static uint32_t timer_ticks;
static uint8_t queue[QLEN][PKT_MAX];
static uint8_t qkind[QLEN];   /* 0 vendor packet, 1 connect, 2 disconnect */
static unsigned qhead;
static unsigned qcount;

enum { K_PACKET = 0, K_CONNECT = 1, K_DISCONNECT = 2 };

static void hexs(char *out, size_t cap, const uint8_t *v, unsigned n)
{
  size_t k = 0;
  for (unsigned i = 0; i < n && k + 3 < cap; ++i) {
    k += (size_t)snprintf(out + k, cap - k, "%02x", v[i]);
  }
  out[k] = '\0';
}

static void enqueue(uint8_t kind, const uint8_t *pkt)
{
  if (qcount == QLEN) {
    return;
  }
  const unsigned i = (qhead + qcount) % QLEN;
  qkind[i] = kind;
  if (pkt != NULL) {
    memcpy(queue[i], pkt, PKT_MAX);
  }
  ++qcount;
}

/* ---- ACI (CPU2 side, through the IPCC mailbox in reality) ----------------- */

void SVCCTL_RegisterSvcHandler(SVC_CTL_p_EvtHandler_t h)
{
  svc_handler = h;
}

tBleStatus aci_gatt_add_service(uint8_t Service_UUID_Type, const Service_UUID_t *Service_UUID,
                                uint8_t Service_Type, uint8_t Max_Attribute_Records,
                                uint16_t *Service_Handle)
{
  char u[40];
  char a[128];
  hexs(u, sizeof u, Service_UUID->Service_UUID_128, 16);
  snprintf(a, sizeof a, "{\"uuid_type\":%u,\"uuid\":\"%s\",\"type\":%u,\"records\":%u}",
           Service_UUID_Type, u, Service_Type, Max_Attribute_Records);
  const uint8_t st = fake_command("aci_gatt_add_service", a);
  if (st == 0u) {
    *Service_Handle = fake_gatt_add_service(Service_UUID->Service_UUID_128);
    fake_log_response("aci_gatt_add_service", *Service_Handle);
  }
  return st;
}

tBleStatus aci_gatt_add_char(uint16_t Service_Handle, uint8_t Char_UUID_Type,
                             const Char_UUID_t *Char_UUID, uint16_t Char_Value_Length,
                             uint8_t Char_Properties, uint8_t Security_Permissions,
                             uint8_t GATT_Evt_Mask, uint8_t Enc_Key_Size, uint8_t Is_Variable,
                             uint16_t *Char_Handle)
{
  char u[40];
  char a[200];
  hexs(u, sizeof u, Char_UUID->Char_UUID_128, 16);
  snprintf(a, sizeof a,
           "{\"service\":%u,\"uuid_type\":%u,\"uuid\":\"%s\",\"len\":%u,\"props\":%u,"
           "\"perm\":%u,\"evt_mask\":%u,\"key\":%u,\"variable\":%u}",
           Service_Handle, Char_UUID_Type, u, Char_Value_Length, Char_Properties,
           Security_Permissions, GATT_Evt_Mask, Enc_Key_Size, Is_Variable);
  const uint8_t st = fake_command("aci_gatt_add_char", a);
  if (st == 0u) {
    *Char_Handle = fake_gatt_add_char(Service_Handle, Char_UUID->Char_UUID_128,
                                      (uint8_t)Char_Value_Length, Char_Properties);
    fake_log_response("aci_gatt_add_char", *Char_Handle);
  }
  return st;
}

tBleStatus aci_gatt_update_char_value(uint16_t Service_Handle, uint16_t Char_Handle,
                                      uint8_t Val_Offset, uint8_t Char_Value_Length,
                                      const uint8_t *Char_Value)
{
  char v[80];
  char a[160];
  hexs(v, sizeof v, Char_Value, Char_Value_Length);
  snprintf(a, sizeof a, "{\"service\":%u,\"char\":%u,\"offset\":%u,\"value\":\"%s\"}",
           Service_Handle, Char_Handle, Val_Offset, v);
  uint8_t st = fake_command("aci_gatt_update_char_value", a);
  if (st == 0u && !fake_gatt_update(Char_Handle, Char_Value, Char_Value_Length)) {
    st = BLE_STATUS_FAILED;
  }
  return st;
}

tBleStatus aci_gap_set_non_discoverable(void)
{
  const uint8_t st = fake_command("aci_gap_set_non_discoverable", "{}");
  if (st == 0u) {
    fake_set_advertising(false, NULL);
  }
  return st;
}

tBleStatus aci_gap_set_discoverable(uint8_t Advertising_Type, uint16_t Advertising_Interval_Min,
                                    uint16_t Advertising_Interval_Max, uint8_t Own_Address_Type,
                                    uint8_t Advertising_Filter_Policy, uint8_t Local_Name_Length,
                                    const uint8_t *Local_Name, uint8_t Service_Uuid_length,
                                    const uint8_t *Service_Uuid_List, uint16_t Conn_Interval_Min,
                                    uint16_t Conn_Interval_Max)
{
  char name[32] = {0};
  char uuids[48];
  char a[256];
  if (Local_Name_Length > 1u && Local_Name_Length < sizeof name) {
    memcpy(name, Local_Name + 1, Local_Name_Length - 1u);
  }
  hexs(uuids, sizeof uuids, Service_Uuid_List, Service_Uuid_length);
  snprintf(a, sizeof a,
           "{\"type\":%u,\"imin\":%u,\"imax\":%u,\"own_addr\":%u,\"filter\":%u,"
           "\"name\":\"%s\",\"uuids\":\"%s\",\"cmin\":%u,\"cmax\":%u}",
           Advertising_Type, Advertising_Interval_Min, Advertising_Interval_Max,
           Own_Address_Type, Advertising_Filter_Policy, name, uuids, Conn_Interval_Min,
           Conn_Interval_Max);
  const uint8_t st = fake_command("aci_gap_set_discoverable", a);
  if (st == 0u) {
    fake_set_advertising(true, name);
    fake_set_adv_uuids(Service_Uuid_List, Service_Uuid_length);
  }
  return st;
}

/* ---- sequencer and timer server ------------------------------------------- */

void UTIL_SEQ_RegTask(UTIL_SEQ_bm_t TaskId_bm, uint32_t Flags, void (*Task)(void))
{
  (void)Flags;
  for (unsigned i = 0; i < MAX_TASKS; ++i) {
    if (TaskId_bm == (1u << i)) {
      tasks[i] = Task;
    }
  }
}

void UTIL_SEQ_SetTask(UTIL_SEQ_bm_t TaskId_bm, uint32_t Task_Prio)
{
  (void)Task_Prio;
  pending_tasks |= TaskId_bm;
}

HW_TS_ReturnStatus_t HW_TS_Create(uint32_t TimerProcessID, uint8_t *pTimerId,
                                  HW_TS_Mode_t TimerMode, HW_TS_pTimerCb_t pTimerCallBack)
{
  (void)TimerProcessID;
  if (TimerMode != hw_ts_Repeated || pTimerCallBack == NULL) {
    return hw_ts_Failed;
  }
  *pTimerId = 1u;
  timer_cb = pTimerCallBack;
  return hw_ts_Successful;
}

void HW_TS_Start(uint8_t TimerID, uint32_t timeout_ticks)
{
  (void)TimerID;
  timer_ticks = timeout_ticks;
}

/* ---- template model --------------------------------------------------------- */

/* app_ble.c Adv_Request(APP_BLE_FAST_ADV): template data, name "MyCST". */
static void template_adv_request(void)
{
  (void)fake_command("template:Adv_Request", "{\"name\":\"MyCST\"}");
  fake_set_advertising(true, "MyCST");
  fake_set_adv_uuids(NULL, 0u);   /* template data: name and manufacturer data */
}

void wb_template_set_hooks(bool init_hook, bool disconn_hook)
{
  hook_init = init_hook;
  hook_disconn = disconn_hook;
}

void wb_template_boot(void)
{
  svc_handler = NULL;
  pending_tasks = 0u;
  timer_cb = NULL;
  qhead = 0u;
  qcount = 0u;
  memset(tasks, 0, sizeof tasks);
  fake_set_ctx(CTX_DISPATCH);       /* APP_BLE_Init runs in the system HCI task */
  SVCCTL_InitCustomSvc();           /* from SVCCTL_Init() -> SVCCTL_SvcInit() */
  Custom_APP_Init();
  template_adv_request();
  if (hook_init) {
    Custom_STM_Advertise();         /* USER CODE APP_BLE_Init_2 */
  }
  fake_set_ctx(CTX_TASK);
}

uint32_t wb_timer_ticks(void)
{
  return timer_ticks;
}

void wb_timer_isr(void)
{
  if (timer_cb != NULL) {
    fake_set_ctx(CTX_ISR);
    timer_cb();
    fake_set_ctx(CTX_TASK);
  }
}

void wb_run_hci_task(void)
{
  fake_set_ctx(CTX_DISPATCH);
  while (qcount > 0u) {
    const unsigned i = qhead;
    qhead = (qhead + 1u) % QLEN;
    --qcount;
    if (qkind[i] == K_CONNECT) {
      Custom_App_ConnHandle_Not_evt_t n = {CUSTOM_CONN_HANDLE_EVT, 0x0801u};
      Custom_APP_Notification(&n);
    } else if (qkind[i] == K_DISCONNECT) {
      template_adv_request();                       /* restart advertising */
      Custom_App_ConnHandle_Not_evt_t n = {CUSTOM_DISCON_HANDLE_EVT, 0u};
      Custom_APP_Notification(&n);
      if (hook_disconn) {
        Custom_STM_Advertise();                     /* USER CODE EVT_DISCONN_COMPLETE */
      }
    } else if (svc_handler != NULL) {
      (void)svc_handler(queue[i]);
    }
  }
  fake_set_ctx(CTX_TASK);
}

void wb_run_tasks(void)
{
  while (pending_tasks != 0u) {
    for (unsigned i = 0; i < MAX_TASKS; ++i) {
      if ((pending_tasks & (1u << i)) != 0u) {
        pending_tasks &= ~(1u << i);
        if (tasks[i] != NULL) {
          fake_set_ctx(CTX_TASK);
          tasks[i]();
        }
      }
    }
  }
}

void shim_event_connected(uint16_t conn_handle)
{
  (void)conn_handle;
  enqueue(K_CONNECT, NULL);
}

void shim_event_disconnected(uint16_t conn_handle)
{
  (void)conn_handle;
  fake_set_advertising(false, NULL);
  enqueue(K_DISCONNECT, NULL);
}

void shim_event_cccd(uint16_t conn_handle, uint16_t cccd_handle, uint16_t value)
{
  uint8_t pkt[PKT_MAX] = {0};
  hci_uart_pckt *u = (hci_uart_pckt *)pkt;
  u->type = HCI_EVENT_PKT_TYPE;
  hci_event_pckt *e = (hci_event_pckt *)u->data;
  e->evt = HCI_VENDOR_SPECIFIC_DEBUG_EVT_CODE;
  evt_blecore_aci *b = (evt_blecore_aci *)e->data;
  b->ecode = ACI_GATT_ATTRIBUTE_MODIFIED_VSEVT_CODE;
  aci_gatt_attribute_modified_event_rp0 *m = (aci_gatt_attribute_modified_event_rp0 *)b->data;
  m->Connection_Handle = conn_handle;
  m->Attr_Handle = cccd_handle;
  m->Offset = 0u;
  m->Attr_Data_Length = 2u;
  uint8_t *d = (uint8_t *)m + offsetof(aci_gatt_attribute_modified_event_rp0, Attr_Data);
  d[0] = (uint8_t)value;
  d[1] = (uint8_t)(value >> 8);
  e->plen = (uint8_t)(2u + 8u + 2u);
  enqueue(K_PACKET, pkt);
}

uint32_t HAL_GetTick(void) { return fake_now(); }
void HAL_Delay(uint32_t ms) { fake_set_now(fake_now()+ms); }
