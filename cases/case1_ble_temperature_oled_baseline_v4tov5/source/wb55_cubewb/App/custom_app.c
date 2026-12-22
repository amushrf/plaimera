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
}

void Custom_APP_Init(void)
{
  board_wb55_init();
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
  app_ready = 1u;
}

void Custom_APP_Notification(Custom_App_ConnHandle_Not_evt_t *pNotification)
{
  if (pNotification == NULL || app_ready == 0u) {
    return;
  }
  tsvc_on_link(pNotification->Custom_Evt_Opcode == CUSTOM_CONN_HANDLE_EVT);
}

/* Template button hook; continuous telemetry needs no start button. */
void SW1_Button_Action(void)
{

}

void SW2_Button_Action(void)
{
  /* Not used by temperature telemetry; app_ble.c gives SW2 its own template action. */
}
