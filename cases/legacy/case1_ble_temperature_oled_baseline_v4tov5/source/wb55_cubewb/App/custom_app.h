/*
 * custom_app.h - continuous temperature publisher glue for the STM32CubeWB BLE_Custom
 * template. Keeps the interface app_ble.c expects from the template file of
 * the same name.
 */
#ifndef CUSTOM_APP_H
#define CUSTOM_APP_H

#ifdef __cplusplus
extern "C" {
#endif

#include <stdint.h>

typedef enum
{
  CUSTOM_CONN_HANDLE_EVT,
  CUSTOM_DISCON_HANDLE_EVT,
} Custom_App_Opcode_Notification_evt_t;

typedef struct
{
  Custom_App_Opcode_Notification_evt_t Custom_Evt_Opcode;
  uint16_t ConnectionHandle;
} Custom_App_ConnHandle_Not_evt_t;

void Custom_APP_Init(void);
void Custom_APP_Notification(Custom_App_ConnHandle_Not_evt_t *pNotification);

/* Called by app_ble.c from the SW1/SW2 EXTI path (interrupt context). */
void SW1_Button_Action(void);
void SW2_Button_Action(void);

#ifdef __cplusplus
}
#endif

#endif /* CUSTOM_APP_H */
