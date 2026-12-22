#include "board.h"
#include "sim_board.h"
static int16_t temp=2500;
static unsigned failures,reads;
static bool led;
void sim_board_reset(void){temp=2500;failures=reads=0;led=false;}
void sim_board_set_temp(int16_t c){temp=c;}
void sim_board_fail_reads(unsigned n){failures=n;}
unsigned sim_board_temp_reads(void){return reads;}
bool sim_board_led_fault(void){return led;}
bool board_temp_read(int16_t *c){++reads;if(failures){--failures;return false;}*c=temp;return true;}
void board_led_fault(bool on){led=on;}
void board_wb55_init(void);
extern void HAL_Delay(uint32_t) __attribute__((weak));
void board_wb55_init(void){if(HAL_Delay) HAL_Delay(250u);}
