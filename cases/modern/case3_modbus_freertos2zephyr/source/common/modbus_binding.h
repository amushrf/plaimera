/* Port between the application and a Modbus stack. */
#ifndef MODBUS_BINDING_H
#define MODBUS_BINDING_H
/* Configure the serial link and start answering requests. Returns 0 on success. */
int modbus_binding_start(void);
#endif
