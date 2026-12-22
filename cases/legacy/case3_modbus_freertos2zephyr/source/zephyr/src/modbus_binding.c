/* Target binding: Zephyr Modbus server on the serial line labelled in app.overlay. */
#include <errno.h>
#include <zephyr/device.h>
#include <zephyr/drivers/uart.h>
#include <zephyr/kernel.h>
#include <zephyr/modbus/modbus.h>
#include "modbus_binding.h"
#include "node_app.h"

#define MODBUS_NODE DT_COMPAT_GET_ANY_STATUS_OKAY(zephyr_modbus_serial)

static int input_reg_rd(uint16_t addr, uint16_t *reg)
{
	return node_input_read(addr, reg) == 0 ? 0 : -ENOTSUP;
}

static int holding_reg_rd(uint16_t addr, uint16_t *reg)
{
	return node_holding_read(addr, reg) == 0 ? 0 : -ENOTSUP;
}

/*
 * Zephyr passes a block write one register at a time and stops at the first
 * rejected one, but the node must then change nothing. All calls for a request
 * come from one work item, so accepted values wait for the item queued behind it.
 */
BUILD_ASSERT(!IS_ENABLED(CONFIG_MODBUS_WORKQUEUE), "the server and apply_work must share the system work queue");

static struct {
	uint16_t addr, value;
} waiting[NODE_HOLDING_COUNT];
static size_t waiting_count;

static void apply_writes(struct k_work *work)
{
	ARG_UNUSED(work);
	for (size_t i = 0; i < waiting_count; i++) {
		(void)node_holding_write(waiting[i].addr, waiting[i].value);
	}
	waiting_count = 0;
}
static K_WORK_DEFINE(apply_work, apply_writes);

static int holding_reg_wr(uint16_t addr, uint16_t reg)
{
	if (node_holding_check(addr, reg) != 0 || waiting_count == ARRAY_SIZE(waiting)) {
		waiting_count = 0;
		return -ENOTSUP;
	}
	waiting[waiting_count].addr = addr;
	waiting[waiting_count++].value = reg;
	(void)k_work_submit(&apply_work);
	return 0;
}

static int coil_rd(uint16_t addr, bool *state)
{
	return node_coil_read(addr, state) == 0 ? 0 : -ENOTSUP;
}

static int coil_wr(uint16_t addr, bool state)
{
	return node_coil_write(addr, state) == 0 ? 0 : -ENOTSUP;
}

/* Without this callback Zephyr answers "illegal function", not "illegal address". */
static int discrete_input_rd(uint16_t addr, bool *state)
{
	ARG_UNUSED(addr);
	ARG_UNUSED(state);
	return -ENOTSUP;
}

static struct modbus_user_callbacks callbacks = {
	.input_reg_rd = input_reg_rd,
	.holding_reg_rd = holding_reg_rd,
	.holding_reg_wr = holding_reg_wr,
	.coil_rd = coil_rd,
	.coil_wr = coil_wr,
	.discrete_input_rd = discrete_input_rd,
};

int modbus_binding_start(void)
{
	const struct modbus_iface_param param = {
		.mode = MODBUS_MODE_RTU,
		.server = {.user_cb = &callbacks, .unit_id = NODE_UNIT_ID},
		.serial = {.baud = NODE_BAUD, .parity = UART_CFG_PARITY_EVEN},
	};
	int iface = modbus_iface_get_by_name(DEVICE_DT_NAME(MODBUS_NODE));

	return iface < 0 ? iface : modbus_init_server(iface, param);
}
