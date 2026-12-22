/* Legacy binding: FreeModbus slave in a FreeRTOS task. */
#include "FreeRTOS.h"
#include "task.h"
#include "mb.h"
#include "modbus_binding.h"
#include "node_app.h"

static void modbus_task(void *arg)
{
	(void)arg;
	for (;;) {
		(void)eMBPoll();
	}
}

int modbus_binding_start(void)
{
	if (eMBInit(MB_RTU, NODE_UNIT_ID, 0, NODE_BAUD, MB_PAR_EVEN) != MB_ENOERR) {
		return -1;
	}
	if (eMBEnable() != MB_ENOERR) {
		return -1;
	}
	return xTaskCreate(modbus_task, "modbus", configMINIMAL_STACK_SIZE * 2, NULL, 3, NULL) == pdPASS ? 0 : -1;
}

/* FreeModbus passes the frame address plus one and big-endian register bytes. */
eMBErrorCode eMBRegInputCB(UCHAR *buffer, USHORT address, USHORT count)
{
	for (USHORT i = 0; i < count; i++) {
		uint16_t value;
		if (node_input_read(address - 1 + i, &value) != 0) {
			return MB_ENOREG;
		}
		*buffer++ = (UCHAR)(value >> 8);
		*buffer++ = (UCHAR)(value & 0xFF);
	}
	return MB_ENOERR;
}

eMBErrorCode eMBRegHoldingCB(UCHAR *buffer, USHORT address, USHORT count, eMBRegisterMode mode)
{
	uint16_t value;
	if (mode == MB_REG_READ) {
		for (USHORT i = 0; i < count; i++) {
			if (node_holding_read(address - 1 + i, &value) != 0) {
				return MB_ENOREG;
			}
			*buffer++ = (UCHAR)(value >> 8);
			*buffer++ = (UCHAR)(value & 0xFF);
		}
		return MB_ENOERR;
	}
	/* Check the whole block first, so a rejected write changes nothing. */
	for (USHORT i = 0; i < count; i++) {
		if (node_holding_check(address - 1 + i, (uint16_t)(buffer[2 * i] << 8 | buffer[2 * i + 1])) != 0) {
			return MB_ENOREG;
		}
	}
	for (USHORT i = 0; i < count; i++) {
		(void)node_holding_write(address - 1 + i, (uint16_t)(buffer[2 * i] << 8 | buffer[2 * i + 1]));
	}
	return MB_ENOERR;
}

eMBErrorCode eMBRegCoilsCB(UCHAR *buffer, USHORT address, USHORT count, eMBRegisterMode mode)
{
	if (address < 1 || address - 1 + count > NODE_COIL_COUNT) {
		return MB_ENOREG;
	}
	for (USHORT i = 0; i < count; i++) {
		bool on;
		if (mode == MB_REG_READ) {
			(void)node_coil_read(address - 1 + i, &on);
			buffer[i / 8] = (UCHAR)((buffer[i / 8] & ~(1u << (i % 8))) | ((on ? 1u : 0u) << (i % 8)));
		} else {
			on = (buffer[i / 8] >> (i % 8)) & 1u;
			(void)node_coil_write(address - 1 + i, on);
		}
	}
	return MB_ENOERR;
}

eMBErrorCode eMBRegDiscreteCB(UCHAR *buffer, USHORT address, USHORT count)
{
	(void)buffer;
	(void)address;
	(void)count;
	return MB_ENOREG;
}
