#ifndef SIM_BOARD_H
#define SIM_BOARD_H
#include <stdbool.h>
#include <stdint.h>
void sim_board_reset(void);
void sim_board_set_temp(int16_t centi);
void sim_board_fail_reads(unsigned n);
unsigned sim_board_temp_reads(void);
bool sim_board_led_fault(void);
#endif
