/*
 * port_bluenrgms.h - BLE binding for the legacy board: STM32F407 host,
 * BlueNRG-MS network processor on X-NUCLEO-IDB05A1, ACI over SPI1
 * (X-CUBE-BLE1 v6.2.2). Implements tsvc_port.h.
 */
#ifndef PORT_BLUENRGMS_H
#define PORT_BLUENRGMS_H

#include <stdint.h>

/* Reset the BlueNRG-MS, initialise GATT and GAP, create the TDM service.
 * Returns 0 or the first non-zero ACI status. Blocks about 100 ms. */
uint8_t port_bluenrgms_init(void);

/* Main-loop work: drain stack events (hci_user_evt_proc) and keep
 * advertising while no central is connected. */
void port_bluenrgms_process(uint32_t now_ms);

#endif /* PORT_BLUENRGMS_H */
