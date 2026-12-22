/*
 * probe_wb.c - probe application for the STM32WB host model.
 *
 * Records the reference transport traces from which Plaimera builds its CPU2
 * replay model (algorithm A8). It is written from the CubeWB API and the
 * TEMP-1 contract only and shares no code with the target binding (custom_stm.c,
 * custom_app.c), so the traces do not encode the reference solution (open
 * input O7 asks for exactly that independence).
 *
 * The probe walks the stack through every state the binding can meet:
 * database creation, initial values, the template's advertising and the
 * advertising hook, connection, CCCD writes, value updates with and without a
 * link, a refused update and its retry, a refused advertising request and its
 * retry, disconnection and a second connection.
 *
 * Usage: probe_wb --out FILE   (command log, JSON lines, origin host_model)
 */
#include "custom_app.h"
#include "custom_stm.h"
#include "fake_stack.h"
#include "temperature_contract.h"
#include "wb_fake.h"
#include "wb_stub.h"

#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static uint16_t svc;
static uint16_t h_temp;


static SVCCTL_EvtAckStatus_t probe_handler(void *event)
{
  (void)event;   /* the probe records stimuli; it does not interpret them */
  return SVCCTL_EvtNotAck;
}

static void update(uint16_t h, uint8_t len, uint8_t fill)
{
  uint8_t v[TEMP_TEMP_LEN];
  memset(v, fill, sizeof v);
  (void)aci_gatt_update_char_value(svc, h, 0u, len, v);
}

/* ---- the four template entry points, minimal --------------------------- */

void SVCCTL_InitCustomSvc(void)
{
  Service_UUID_t s;
  Char_UUID_t c;
  SVCCTL_RegisterSvcHandler(probe_handler);
  memcpy(s.Service_UUID_128, temperature_uuid_service, 16);
  (void)aci_gatt_add_service(UUID_TYPE_128, &s, PRIMARY_SERVICE, 4u, &svc);
  memcpy(c.Char_UUID_128, temperature_uuid_temp, 16);
  (void)aci_gatt_add_char(svc, UUID_TYPE_128, &c, TEMP_TEMP_LEN,
                          CHAR_PROP_READ | CHAR_PROP_NOTIFY, ATTR_PERMISSION_NONE,
                          GATT_NOTIFY_ATTRIBUTE_WRITE, 0x10u, CHAR_VALUE_LEN_CONSTANT,
                          &h_temp);

  update(h_temp, TEMP_TEMP_LEN, 0u);
}

void Custom_APP_Init(void)
{
  update(h_temp, TEMP_TEMP_LEN, 1u);   /* values before advertising starts */
}

void Custom_APP_Notification(Custom_App_ConnHandle_Not_evt_t *n)
{
  (void)n;
}

void Custom_STM_Advertise(void)
{
  static const uint8_t name[] = {AD_TYPE_COMPLETE_LOCAL_NAME, 'W', 'B', '-', 'T'};
  uint8_t uuids[17] = {AD_TYPE_128_BIT_SERV_UUID_CMPLT_LIST};
  memcpy(&uuids[1], temperature_uuid_service, 16);
  (void)aci_gap_set_non_discoverable();
  if (aci_gap_set_discoverable(ADV_IND, CFG_FAST_CONN_ADV_INTERVAL_MIN,
                               CFG_FAST_CONN_ADV_INTERVAL_MAX, CFG_BLE_ADDRESS_TYPE,
                               NO_WHITE_LIST_USE, sizeof name, name, sizeof uuids, uuids,
                               0u, 0u) != BLE_STATUS_SUCCESS) {
    /* retried by the script below, from task context */
  }
}

/* ---- script ---------------------------------------------------------------- */

static void task_updates(void)
{
  fake_set_ctx(CTX_TASK);
  update(h_temp, TEMP_TEMP_LEN, 3u);
}

static void advance(uint32_t ms)
{
  fake_set_now(fake_now() + ms);
  wb_run_hci_task();
}

int main(int argc, char **argv)
{
  FILE *out = NULL;
  bool startup_refusal = false;
  for (int i = 1; i < argc; ++i) {
    if (strcmp(argv[i], "--startup-refusal") == 0) startup_refusal = true;
    if (strcmp(argv[i], "--out") == 0 && i + 1 < argc) {
      out = fopen(argv[++i], "w");
    }
  }
  if (out == NULL) {
    fprintf(stderr, "usage: %s --out FILE\n", argv[0]);
    return 2;
  }
  fake_reset("stm32wb", out);
  if (startup_refusal) fake_inject("aci_gatt_update_char_value", 0u, 1u, BLE_STATUS_INSUFFICIENT_RESOURCES);
  wb_template_set_hooks(true, true);
  wb_template_boot();                    /* database, values, template adv, hook */

  if (startup_refusal) { fclose(out); return 0; }
  task_updates();                        /* updates while advertising */

  /* a refused advertising request (non-discoverable is accepted), then retry */
  fake_inject("aci_gap_set_discoverable", 0u, 1u, 0x0cu);
  fake_set_ctx(CTX_TASK);
  Custom_STM_Advertise();
  Custom_STM_Advertise();

  for (int cycle = 0; cycle < 2; ++cycle) {
    fake_peer_connect();
    advance(10u);
    task_updates();                      /* connected, not subscribed */
    advance(10u);
    fake_peer_write_cccd(temperature_uuid_temp, 0x0001u);
    advance(10u);
    task_updates();                      /* connected, subscribed */
    fake_inject("aci_gatt_update_char_value", 0u, 1u, BLE_STATUS_INSUFFICIENT_RESOURCES);
    update(h_temp, TEMP_TEMP_LEN, 5u);    /* refused */
    update(h_temp, TEMP_TEMP_LEN, 5u);    /* retried */
    fake_peer_write_cccd(temperature_uuid_temp, 0x0000u);
    advance(10u);
    fake_peer_write_cccd(temperature_uuid_temp, 0x0001u);
    advance(10u);
    fake_peer_disconnect();
    advance(10u);                        /* template adv, DISCON, hook */
    task_updates();                      /* advertising again */
  }
  fclose(out);
  printf("probe_wb: %u stack refusals recorded\n", fake_refusals());
  return 0;
}
