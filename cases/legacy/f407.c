/* Standalone AC6 smoke-test startup for STM32F407VG. No HAL, interrupts,
 * external peripherals or C runtime initialization. Use only initialized
 * locals and read-only data in legacy_check. This replaces vendor startup. */
#include <stdint.h>
#define REG(addr) (*(volatile uint32_t *)(addr))
extern int legacy_check(void);
volatile int check_result;
static void fault(void) { for (;;) {} }
void Reset_Handler(void) {
    REG(0x40023830u) |= 1u << 3; /* RCC_AHB1ENR.GPIODEN */
    (void)REG(0x40023830u);
    REG(0x40020c00u) = (REG(0x40020c00u) & ~0x33000000u) | 0x11000000u;
    check_result = legacy_check();
    REG(0x40020c18u) = check_result ? (1u << 14) : (1u << 12);
    for (;;) {}
}

__attribute__((section("RESET"), used))
const uintptr_t vectors[16] = {
    0x20020000u, (uintptr_t)Reset_Handler, (uintptr_t)fault, (uintptr_t)fault,
    (uintptr_t)fault, (uintptr_t)fault, (uintptr_t)fault, 0, 0, 0, 0,
    (uintptr_t)fault, (uintptr_t)fault, 0, (uintptr_t)fault, (uintptr_t)fault
};
