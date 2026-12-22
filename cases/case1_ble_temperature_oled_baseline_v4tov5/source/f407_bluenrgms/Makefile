# Legacy realisation: STM32F407G-DISC1 + X-NUCLEO-IDB05A1 (BlueNRG-MS).
#
#   make                 both variants: build/fixture and build/live
#   make VARIANT=fixture      one variant
#   make size            section sizes
#
# Vendor code is not stored in this repository. python -m plaimera fetch puts
# the pinned releases in the case artifacts folder (see docs/04_build_and_verify.md).

VENDOR    ?= $(if $(wildcard ../../vendor),../../vendor,../../artifacts)
PREFIX    ?= arm-none-eabi-
CC        := $(PREFIX)gcc
OBJCOPY   := $(PREFIX)objcopy
SIZE      := $(PREFIX)size

HAL_DIR   := $(VENDOR)/stm32f4xx_hal_driver
CMSIS_INC := $(VENDOR)/STM32CubeF4/Drivers/CMSIS/Include
DEV_DIR   := $(VENDOR)/cmsis_device_f4
BLE_DIR   := $(VENDOR)/X-CUBE-BLE1/Middlewares/ST/BlueNRG-MS
COMMON    := ../common

APP_SRC   := $(wildcard Core/Src/*.c) \
             $(COMMON)/temperature_app.c $(COMMON)/tsvc.c $(COMMON)/temperature_contract.c $(COMMON)/tmp125.c \
             $(COMMON)/syscalls_min.c

HAL_SRC   := $(addprefix $(HAL_DIR)/Src/stm32f4xx_hal, .c _cortex.c _rcc.c _rcc_ex.c \
               _gpio.c _exti.c _dma.c _dma_ex.c _spi.c _pwr.c _pwr_ex.c \
               _flash.c _flash_ex.c)
BLE_SRC   := $(BLE_DIR)/hci/hci_le.c \
             $(BLE_DIR)/hci/hci_tl_patterns/Basic/hci_tl.c \
             $(BLE_DIR)/hci/controller/bluenrg_gap_aci.c \
             $(BLE_DIR)/hci/controller/bluenrg_gatt_aci.c \
             $(BLE_DIR)/hci/controller/bluenrg_hal_aci.c \
             $(BLE_DIR)/utils/ble_list.c
SYS_SRC   := $(DEV_DIR)/Source/Templates/system_stm32f4xx.c
ASM_SRC   := $(DEV_DIR)/Source/Templates/gcc/startup_stm32f407xx.s

ARCH      := -mcpu=cortex-m4 -mthumb -mfpu=fpv4-sp-d16 -mfloat-abi=hard
DEFS      := -DSTM32F407xx -DUSE_HAL_DRIVER
INCS      := -ICore/Inc -I$(COMMON) \
             -isystem $(HAL_DIR)/Inc -isystem $(CMSIS_INC) -isystem $(DEV_DIR)/Include \
             -isystem $(BLE_DIR)/includes -isystem $(BLE_DIR)/hci/hci_tl_patterns/Basic \
             -isystem $(BLE_DIR)/utils
COMMONF   := $(ARCH) -std=c11 -Os -g3 -ffunction-sections -fdata-sections $(DEFS) $(INCS)
APPWARN   := -Wall -Wextra -Werror
VENDWARN  := -Wall -Wno-unused-parameter
LDFLAGS   := $(ARCH) --specs=nano.specs --specs=nosys.specs -TSTM32F407VGTx_FLASH.ld \
             -Wl,--gc-sections -Wl,--print-memory-usage

VARIANT   ?=
VARIANTS  := fixture live
PROJECT   := temperature_f407_bluenrgms

.PHONY: all clean size check-vendor $(VARIANTS)
all: $(if $(VARIANT),$(VARIANT),$(VARIANTS))

check-vendor:
	@test -f $(HAL_DIR)/Inc/stm32f4xx_hal.h || { echo "missing $(HAL_DIR); run python -m plaimera fetch"; exit 2; }
	@test -f $(BLE_DIR)/hci/hci_le.c || { echo "missing $(BLE_DIR); run python -m plaimera fetch"; exit 2; }

# One rule set per variant: objects go to build/<variant>/.
define variant_rules
$(1)_DEF := $(if $(filter live,$(1)),-DTEMP_VARIANT_LIVE,)
$(1)_APP_OBJ := $$(patsubst %.c,build/$(1)/app/%.o,$$(notdir $$(APP_SRC)))
$(1)_VND_OBJ := $$(patsubst %.c,build/$(1)/vendor/%.o,$$(notdir $$(HAL_SRC) $$(BLE_SRC) $$(SYS_SRC))) \
                build/$(1)/vendor/startup_stm32f407xx.o

$(1): check-vendor build/$(1)/$(PROJECT).elf build/$(1)/$(PROJECT).bin build/$(1)/$(PROJECT).hex

build/$(1)/$(PROJECT).elf: $$($(1)_APP_OBJ) $$($(1)_VND_OBJ) STM32F407VGTx_FLASH.ld
	$$(CC) $$(LDFLAGS) -Wl,-Map=build/$(1)/$(PROJECT).map $$($(1)_APP_OBJ) $$($(1)_VND_OBJ) -o $$@

build/$(1)/$(PROJECT).bin: build/$(1)/$(PROJECT).elf
	$$(OBJCOPY) -O binary $$< $$@
build/$(1)/$(PROJECT).hex: build/$(1)/$(PROJECT).elf
	$$(OBJCOPY) -O ihex $$< $$@

build/$(1)/app/%.o: Core/Src/%.c | build/$(1)/app
	$$(CC) $$(COMMONF) $$(APPWARN) $$($(1)_DEF) -MMD -MP -c $$< -o $$@
build/$(1)/app/%.o: $(COMMON)/%.c | build/$(1)/app
	$$(CC) $$(COMMONF) $$(APPWARN) -Wpedantic $$($(1)_DEF) -MMD -MP -c $$< -o $$@
build/$(1)/vendor/%.o: $(HAL_DIR)/Src/%.c | build/$(1)/vendor
	$$(CC) $$(COMMONF) $$(VENDWARN) -c $$< -o $$@
build/$(1)/vendor/%.o: $(BLE_DIR)/hci/%.c | build/$(1)/vendor
	$$(CC) $$(COMMONF) $$(VENDWARN) -c $$< -o $$@
build/$(1)/vendor/%.o: $(BLE_DIR)/hci/hci_tl_patterns/Basic/%.c | build/$(1)/vendor
	$$(CC) $$(COMMONF) $$(VENDWARN) -c $$< -o $$@
build/$(1)/vendor/%.o: $(BLE_DIR)/hci/controller/%.c | build/$(1)/vendor
	$$(CC) $$(COMMONF) $$(VENDWARN) -c $$< -o $$@
build/$(1)/vendor/%.o: $(BLE_DIR)/utils/%.c | build/$(1)/vendor
	$$(CC) $$(COMMONF) $$(VENDWARN) -c $$< -o $$@
build/$(1)/vendor/%.o: $(DEV_DIR)/Source/Templates/%.c | build/$(1)/vendor
	$$(CC) $$(COMMONF) $$(VENDWARN) -c $$< -o $$@
build/$(1)/vendor/startup_stm32f407xx.o: $(ASM_SRC) | build/$(1)/vendor
	$$(CC) $$(ARCH) -x assembler-with-cpp -c $$< -o $$@

build/$(1)/app build/$(1)/vendor:
	mkdir -p $$@

-include $$($(1)_APP_OBJ:.o=.d)
endef

$(foreach v,$(VARIANTS),$(eval $(call variant_rules,$(v))))

size:
	@for v in $(VARIANTS); do test -f build/$$v/$(PROJECT).elf && $(SIZE) build/$$v/$(PROJECT).elf; done

clean:
	rm -rf build
