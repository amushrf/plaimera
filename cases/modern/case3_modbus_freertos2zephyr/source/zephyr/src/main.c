#include <zephyr/kernel.h>
#include "modbus_binding.h"
#include "node_app.h"

int main(void)
{
	node_app_init();
	if (modbus_binding_start() != 0) {
		printk("modbus start failed\n");
		return 0;
	}
	if (IS_ENABLED(CONFIG_UART_EMUL)) {
		return 0; /* the harness advances the application clock */
	}
	for (;;) {
		k_sleep(K_SECONDS(1));
		node_app_tick_1s();
	}
}
