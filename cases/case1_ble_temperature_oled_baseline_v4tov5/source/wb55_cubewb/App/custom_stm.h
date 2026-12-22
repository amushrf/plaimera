/*
 * custom_stm.h - temperature service on STM32WB55 CPU1, ACI over IPCC to the CPU2
 * full stack (STM32CubeWB v1.24.0). Replaces the BLE_Custom template file of
 * the same name and implements tsvc_port.h.
 */
#ifndef CUSTOM_STM_H
#define CUSTOM_STM_H

#ifdef __cplusplus
extern "C" {
#endif

#include <stdbool.h>
#include <stdint.h>

/* Called by the template's SVCCTL_Init(): builds the GATT database. */
void SVCCTL_InitCustomSvc(void);

/* Called from app_ble.c (USER CODE blocks APP_BLE_Init_2 and
 * EVT_DISCONN_COMPLETE) right after the template's Adv_Request(): replace the
 * template advertising with the board name and the 128-bit service UUID. */
void Custom_STM_Advertise(void);

/* Tick-task work: retry advertising once per second after a refusal. */
void Custom_STM_Process(uint32_t now_ms, bool connected);

#ifdef __cplusplus
}
#endif

#endif /* CUSTOM_STM_H */
