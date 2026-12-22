#ifndef TEMPERATURE_APP_H
#define TEMPERATURE_APP_H
#include <stdbool.h>
#include <stdint.h>
typedef struct {bool fixture;} temperature_config_t;
extern const temperature_config_t temperature_config_fixture,temperature_config_live;
typedef struct {uint32_t samples,sensor_errors;int16_t last_temperature_centi;} temperature_stats_t;
bool temperature_init(const temperature_config_t *cfg,uint32_t now_ms);
/* Continuous acquisition: connections and subscriptions never start/stop it. */
void temperature_step(uint32_t now_ms);
bool temperature_ready(void);
void temperature_get_stats(temperature_stats_t *out);
#endif
