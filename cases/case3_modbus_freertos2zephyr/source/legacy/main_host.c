/* Host image of the legacy node: FreeRTOS POSIX port, FreeModbus, scenario driver. */
#include <stdio.h>
#include <stdlib.h>
#include "FreeRTOS.h"
#include "task.h"
#include "modbus_binding.h"
#include "node_app.h"
#include "port/port_host.h"
#include "../harness/scenarios.h"

static const struct scenario *selected;

static void hex(const uint8_t *p, size_t n)
{
	for (size_t i = 0; i < n; i++) {
		printf("%02x", p[i]);
	}
}

static void harness(void *arg)
{
	(void)arg;
	vTaskDelay(5);
	port_host_line_idle();
	vTaskDelay(5);
	for (size_t i = 0; i < selected->count; i++) {
		const struct step *s = &selected->steps[i];
		uint8_t frame[32], reply[300];
		if (s->kind == KIND_TICK) {
			for (int n = 0; n < s->frame[0]; n++) {
				node_app_tick_1s();
			}
			continue;
		}
		size_t n = frame_with_crc(s, frame);
		size_t r = port_host_exchange(frame, n, reply);
		printf("TRACE {\"event\":\"exchange\",\"name\":\"%s\",\"request\":\"", s->name);
		hex(frame, n);
		printf("\",\"response\":\"");
		hex(reply, r);
		printf("\"}\n");
	}
	printf("TRACE {\"event\":\"result\",\"steps\":%zu}\n", selected->count);
	fflush(stdout);
	exit(0);
}

int main(int argc, char **argv)
{
	selected = scenario_by_name(argc > 1 ? argv[1] : NULL);
	if (!selected) {
		fprintf(stderr, "unknown scenario\n");
		return 2;
	}
	node_app_init();
	if (modbus_binding_start() != 0) {
		return 3;
	}
	xTaskCreate(harness, "harness", configMINIMAL_STACK_SIZE * 4, NULL, 2, NULL);
	vTaskStartScheduler();
	return 4;
}
