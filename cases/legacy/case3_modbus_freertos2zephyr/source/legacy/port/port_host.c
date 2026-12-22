/* FreeModbus port: FreeRTOS queue for events, simulated UART and T3.5 timer.
 * The harness plays the UART interrupts; no serial hardware is involved. */
#include "FreeRTOS.h"
#include "queue.h"
#include "mb.h"
#include "mbport.h"
#include "port_host.h"

static QueueHandle_t events;
static volatile BOOL rx_on, tx_on;
static CHAR rx_byte;
static uint8_t tx[300];
static size_t tx_len;

BOOL xMBPortEventInit(void)
{
	events = xQueueCreate(4, sizeof(eMBEventType));
	return events != NULL;
}
BOOL xMBPortEventPost(eMBEventType e) { return xQueueSend(events, &e, 0) == pdPASS; }
BOOL xMBPortEventGet(eMBEventType *e) { return xQueueReceive(events, e, portMAX_DELAY) == pdPASS; }

BOOL xMBPortSerialInit(UCHAR port, ULONG baud, UCHAR bits, eMBParity parity)
{
	(void)port; (void)baud; (void)bits; (void)parity;
	return TRUE;
}
void vMBPortSerialEnable(BOOL rx, BOOL txe) { rx_on = rx; tx_on = txe; }
BOOL xMBPortSerialGetByte(CHAR *b) { *b = rx_byte; return TRUE; }
BOOL xMBPortSerialPutByte(CHAR b)
{
	if (tx_len < sizeof(tx)) {
		tx[tx_len++] = (uint8_t)b;
	}
	return TRUE;
}
BOOL xMBPortTimersInit(USHORT t) { (void)t; return TRUE; }
void vMBPortTimersEnable(void) {}
void vMBPortTimersDisable(void) {}
void vMBPortTimersDelay(USHORT ms) { vTaskDelay(pdMS_TO_TICKS(ms)); }

/* An interrupt handler finishes before any task it woke can run. */
static void as_interrupt(BOOL (*handler)(void))
{
	vTaskSuspendAll();
	(void)handler();
	(void)xTaskResumeAll();
}

void port_host_line_idle(void) { as_interrupt(pxMBPortCBTimerExpired); }

size_t port_host_exchange(const uint8_t *frame, size_t len, uint8_t *reply)
{
	tx_len = 0;
	for (size_t i = 0; i < len && rx_on; i++) {
		rx_byte = (CHAR)frame[i];
		as_interrupt(pxMBFrameCBByteReceived);
	}
	as_interrupt(pxMBPortCBTimerExpired);
	for (int ms = 0; ms < 50 && !tx_on; ms++) {
		vTaskDelay(1);
	}
	while (tx_on) {
		as_interrupt(pxMBFrameCBTransmitterEmpty);
	}
	vTaskDelay(2);
	memcpy(reply, tx, tx_len);
	return tx_len;
}
