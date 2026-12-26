/* Included before every file of the host build. The HAL updates some registers with
 * exclusive-access instructions that a PC does not have; one thread needs none. */
#include HAL_HEADER
#undef ATOMIC_SET_BIT
#undef ATOMIC_CLEAR_BIT
#undef ATOMIC_MODIFY_REG
#define ATOMIC_SET_BIT(reg, bits)          SET_BIT(reg, bits)
#define ATOMIC_CLEAR_BIT(reg, bits)        CLEAR_BIT(reg, bits)
#define ATOMIC_MODIFY_REG(reg, mask, bits) MODIFY_REG(reg, mask, bits)
