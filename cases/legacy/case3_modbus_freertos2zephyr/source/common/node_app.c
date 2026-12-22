#include "node_app.h"

/* Deterministic fixture instead of a sensor, including a negative value. */
static const int16_t fixture[] = {2150, 2175, -525, 2200};

static uint16_t holding[NODE_HOLDING_COUNT];
static uint16_t samples, elapsed;
static int16_t temperature;
static bool alarm_enable;

void node_app_init(void)
{
	holding[0] = 1;
	holding[1] = 2180;
	holding[2] = 0;
	samples = 0;
	elapsed = 0;
	temperature = 0;
	alarm_enable = false;
}

void node_app_tick_1s(void)
{
	if (++elapsed < holding[0]) {
		return;
	}
	elapsed = 0;
	temperature = fixture[samples % (sizeof(fixture) / sizeof(fixture[0]))];
	samples++;
}

int node_input_read(uint16_t addr, uint16_t *value)
{
	switch (addr) {
	case 0:
		*value = (uint16_t)temperature;
		return 0;
	case 1:
		*value = (samples ? 1u : 0u) |
			 ((alarm_enable && temperature > (int16_t)holding[1]) ? 2u : 0u);
		return 0;
	case 2:
		*value = samples;
		return 0;
	default:
		return -1;
	}
}

int node_holding_read(uint16_t addr, uint16_t *value)
{
	if (addr >= NODE_HOLDING_COUNT) {
		return -1;
	}
	*value = holding[addr];
	return 0;
}

int node_holding_check(uint16_t addr, uint16_t value)
{
	if (addr >= NODE_HOLDING_COUNT || (addr == 0 && (value < 1 || value > 3600))) {
		return -1;
	}
	return 0;
}

int node_holding_write(uint16_t addr, uint16_t value)
{
	if (node_holding_check(addr, value) != 0) {
		return -1;
	}
	holding[addr] = value;
	return 0;
}

int node_coil_read(uint16_t addr, bool *value)
{
	if (addr >= NODE_COIL_COUNT) {
		return -1;
	}
	*value = addr == 0 ? alarm_enable : false;
	return 0;
}

int node_coil_write(uint16_t addr, bool value)
{
	if (addr >= NODE_COIL_COUNT) {
		return -1;
	}
	if (addr == 0) {
		alarm_enable = value;
	} else if (value) {
		samples = 0;
	}
	return 0;
}
