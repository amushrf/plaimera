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
