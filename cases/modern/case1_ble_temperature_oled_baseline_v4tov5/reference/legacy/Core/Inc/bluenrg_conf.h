#ifndef BLUENRG_CONF_H
#define BLUENRG_CONF_H

#include "stm32f4xx_hal.h"
#include <string.h>

#define BLE1_DEBUG                 0
#define PRINT_CSV_FORMAT           0
#define HCI_READ_PACKET_SIZE       128
#define HCI_MAX_PAYLOAD_SIZE       128
#define HCI_DEFAULT_TIMEOUT_MS     1000
#define BLUENRG_memcpy             memcpy
#define BLUENRG_memset             memset
#define PRINTF(...)
#define PRINT_CSV(...)

#endif /* BLUENRG_CONF_H */
