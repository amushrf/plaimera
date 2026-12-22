/* Scenario driver for native_sim: plays the Modbus client on the emulated UART. */
#include <zephyr/device.h>
#include <zephyr/drivers/serial/uart_emul.h>
#include <zephyr/kernel.h>
#include <cmdline.h>
#include <posix_native_task.h>
#include <nsi_main.h>
#include "node_app.h"
#include "scenarios.h"

static const struct device *const uart = DEVICE_DT_GET(DT_NODELABEL(modbus_uart));
static char *scenario_name;

/* The UART emulator lists every child node of its bus as a device; the Modbus
 * node has none, so the harness supplies an inert one. */
#define MODBUS_NODE DT_COMPAT_GET_ANY_STATUS_OKAY(zephyr_modbus_serial)
#if DT_NODE_EXISTS(MODBUS_NODE)
DEVICE_DT_DEFINE(MODBUS_NODE, NULL, NULL, NULL, NULL, POST_KERNEL, 99, NULL);
#endif

static void add_options(void)
{
	static struct args_struct_t options[] = {
		{.option = "scenario", .name = "name", .type = 's', .dest = (void *)&scenario_name,
		 .descript = "scenario to run"},
		ARG_TABLE_ENDMARKER};
	native_add_command_line_opts(options);
}
NATIVE_TASK(add_options, PRE_BOOT_1, 1);

static void hex(const uint8_t *p, size_t n)
{
	for (size_t i = 0; i < n; i++) {
		printk("%02x", p[i]);
	}
}

/* The wire takes bytes as they are sent; the driver waits for an empty FIFO. */
static uint8_t reply[300];
static size_t reply_len;

static void on_tx(const struct device *dev, size_t size, void *user_data)
{
	reply_len += uart_emul_get_tx_data(dev, reply + reply_len, sizeof(reply) - reply_len);
}

static void harness(void *a, void *b, void *c)
{
	const struct scenario *selected = scenario_by_name(scenario_name);

	if (!selected) {
		printk("unknown scenario\n");
		nsi_exit(2);
	}
	uart_emul_callback_tx_data_ready_set(uart, on_tx, NULL);
	k_msleep(50);
	for (size_t i = 0; i < selected->count; i++) {
		const struct step *s = &selected->steps[i];
		uint8_t frame[32];

		if (s->kind == KIND_TICK) {
			for (int n = 0; n < s->frame[0]; n++) {
				node_app_tick_1s();
			}
			continue;
		}
		size_t n = frame_with_crc(s, frame);

		reply_len = 0;
		uart_emul_put_rx_data(uart, frame, n);
		k_msleep(100);

		printk("TRACE {\"event\":\"exchange\",\"name\":\"%s\",\"request\":\"", s->name);
		hex(frame, n);
		printk("\",\"response\":\"");
		hex(reply, reply_len);
		printk("\"}\n");
	}
	printk("TRACE {\"event\":\"result\",\"steps\":%u}\n", (unsigned int)selected->count);
	nsi_exit(0);
}
K_THREAD_DEFINE(harness_thread, 4096, harness, NULL, NULL, NULL, 7, 0, 0);
