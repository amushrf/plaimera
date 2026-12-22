/* Target binding. Implement the port in modbus_binding.h with the Zephyr Modbus subsystem. */
#include <errno.h>
#include <zephyr/kernel.h>
#include "modbus_binding.h"
#include "node_app.h"
/* MIGRATE[includes] */

/* MIGRATE[callbacks] */

int modbus_binding_start(void)
{
	/* MIGRATE[start] */
	return 0;
}
