#ifndef APP_H
#define APP_H

#include <stdbool.h>
#include <stdint.h>

int16_t app_sample(uint32_t n);    /* 0.01 degC, from a fixed table: this example has no sensor */
bool app_send(int16_t centi);      /* one line of text, for example "T=-5.25" */

#endif
