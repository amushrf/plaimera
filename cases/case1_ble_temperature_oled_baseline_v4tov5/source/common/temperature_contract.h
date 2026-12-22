#ifndef TEMPERATURE_CONTRACT_H
#define TEMPERATURE_CONTRACT_H
#include <stdint.h>
#define TEMP_TEMP_LEN 2u
#define TEMP_SAMPLE_PERIOD_MS 1000u
#define TEMP_FIXTURE_LEN 3u
extern const int16_t temperature_fixture[TEMP_FIXTURE_LEN];
extern const uint8_t temperature_uuid_service[16];
extern const uint8_t temperature_uuid_temp[16];
void temperature_encode_temp(int16_t centi, uint8_t out[TEMP_TEMP_LEN]);
#endif
