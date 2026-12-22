#ifndef BLE_TEMPERATURE_H
#define BLE_TEMPERATURE_H

#include <stdint.h>

uint8_t BLE_Temperature_Init(int16_t initial_centi);
void BLE_Temperature_Process(void);

extern volatile int16_t last_temperature_centi;
extern volatile uint32_t sensor_errors;
extern volatile uint32_t ble_errors;
extern volatile uint8_t last_ble_error;

#endif /* BLE_TEMPERATURE_H */
