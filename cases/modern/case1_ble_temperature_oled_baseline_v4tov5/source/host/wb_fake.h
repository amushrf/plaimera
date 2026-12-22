/*
 * wb_fake.h - harness controls for the STM32WB template model (host only).
 */
#ifndef WB_FAKE_H
#define WB_FAKE_H

#include <stdbool.h>
#include <stdint.h>

/* Which integration hooks of App/integration_edits.json the template model
 * applies: Custom_STM_Advertise() after the template's Adv_Request at init
 * (USER CODE APP_BLE_Init_2) and after a disconnection (EVT_DISCONN_COMPLETE).
 * Both default to on. */
void wb_template_set_hooks(bool init_hook, bool disconn_hook);
void wb_template_boot(void);   /* APP_BLE_Init order: GATT, app, advertising */
uint32_t wb_timer_ticks(void); /* ticks passed to HW_TS_Start                */
void wb_timer_isr(void);       /* one expiry of the repeated timer (ISR)     */
void wb_run_hci_task(void);    /* deliver queued CPU2 events (HCI task)      */
void wb_run_tasks(void);       /* run every pending sequencer task           */

#endif /* WB_FAKE_H */
