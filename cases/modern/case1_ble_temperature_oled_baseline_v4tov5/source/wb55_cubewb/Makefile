# Target realisation: NUCLEO-WB55RG, CPU1 application, ACI over IPCC to the
# CPU2 full stack. Builds the pinned STM32CubeWB BLE_Custom example after
# integrate.py has replaced its custom service files.
#
#   make                 integrate, then build build/fixture and build/live
#   make VARIANT=live   one variant
#
# CPU2 (wireless stack) is not built here: flash the pinned full-stack binary
# with STM32CubeProgrammer. case.yaml (cpu2) gives its path, digest and address.

VENDOR    ?= $(if $(wildcard ../../vendor),../../vendor,../../artifacts)
SDK       ?= $(VENDOR)/STM32CubeWB
PROJ      := build/project
PREFIX    ?= arm-none-eabi-
CC        := $(PREFIX)gcc
OBJCOPY   := $(PREFIX)objcopy
SIZE      := $(PREFIX)size

HAL       := $(SDK)/Drivers/STM32WBxx_HAL_Driver
WPAN      := $(SDK)/Middlewares/ST/STM32_WPAN

HAL_SRC   := $(addprefix $(HAL)/Src/stm32wbxx_hal, .c _cortex.c _dma.c _dma_ex.c _exti.c \
               _flash.c _flash_ex.c _gpio.c _hsem.c _ipcc.c _rng.c _pwr.c _pwr_ex.c _rcc.c \
               _rcc_ex.c _rtc.c _rtc_ex.c _tim.c _tim_ex.c _uart.c _uart_ex.c)
WPAN_SRC  := $(WPAN)/ble/core/auto/ble_gap_aci.c $(WPAN)/ble/core/auto/ble_gatt_aci.c \
             $(WPAN)/ble/core/auto/ble_hal_aci.c $(WPAN)/ble/core/auto/ble_hci_le.c \
             $(WPAN)/ble/core/auto/ble_l2cap_aci.c $(WPAN)/ble/core/template/osal.c \
             $(WPAN)/ble/svc/Src/svc_ctl.c \
             $(WPAN)/utilities/dbg_trace.c $(WPAN)/utilities/otp.c \
             $(WPAN)/utilities/stm_list.c $(WPAN)/utilities/stm_queue.c \
             $(WPAN)/interface/patterns/ble_thread/tl/hci_tl.c \
             $(WPAN)/interface/patterns/ble_thread/tl/hci_tl_if.c \
             $(WPAN)/interface/patterns/ble_thread/tl/shci_tl.c \
             $(WPAN)/interface/patterns/ble_thread/tl/shci_tl_if.c \
             $(WPAN)/interface/patterns/ble_thread/tl/tl_mbox.c \
             $(WPAN)/interface/patterns/ble_thread/shci/shci.c
UTIL_SRC  := $(SDK)/Utilities/lpm/tiny_lpm/stm32_lpm.c $(SDK)/Utilities/sequencer/stm32_seq.c
BSP_SRC   := $(SDK)/Drivers/BSP/P-NUCLEO-WB55.Nucleo/stm32wbxx_nucleo.c
TPL_SRC   := $(addprefix $(PROJ)/Core/Src/, system_stm32wbxx.c app_debug.c app_entry.c \
               hw_timerserver.c hw_uart.c main.c stm32_lpm_if.c stm32wbxx_hal_msp.c stm32wbxx_it.c) \
             $(PROJ)/STM32_WPAN/App/app_ble.c $(PROJ)/STM32_WPAN/Target/hw_ipcc.c \
             $(PROJ)/STM32CubeIDE/Application/User/Core/syscalls.c \
             $(PROJ)/STM32CubeIDE/Application/User/Core/sysmem.c
TEMP_SRC   := $(addprefix $(PROJ)/STM32_WPAN/App/, custom_app.c custom_stm.c board_wb55.c) \
             $(addprefix $(PROJ)/Temperature_Common/, temperature_app.c tsvc.c temperature_contract.c tmp125.c)
ASM_SRC   := $(PROJ)/STM32CubeIDE/Application/User/Startup/startup_stm32wb55rgvx.s
LDSCRIPT  := $(PROJ)/STM32CubeIDE/STM32WB55RGVX_FLASH.ld

ARCH      := -mcpu=cortex-m4 -mthumb -mfpu=fpv4-sp-d16 -mfloat-abi=hard
DEFS      := -DUSE_HAL_DRIVER -DSTM32WB55xx -DUSE_STM32WBXX_NUCLEO
INCS      := -I$(PROJ)/Core/Inc -I$(PROJ)/STM32_WPAN/App -I$(PROJ)/Temperature_Common \
             -isystem $(HAL)/Inc -isystem $(HAL)/Inc/Legacy \
             -isystem $(SDK)/Drivers/CMSIS/Device/ST/STM32WBxx/Include \
             -isystem $(SDK)/Drivers/CMSIS/Include \
             -isystem $(SDK)/Drivers/BSP/P-NUCLEO-WB55.Nucleo \
             -isystem $(WPAN) -isystem $(WPAN)/ble -isystem $(WPAN)/ble/core \
             -isystem $(WPAN)/ble/core/auto -isystem $(WPAN)/ble/core/template \
             -isystem $(WPAN)/ble/svc/Inc -isystem $(WPAN)/ble/svc/Src \
             -isystem $(WPAN)/interface/patterns/ble_thread \
             -isystem $(WPAN)/interface/patterns/ble_thread/shci \
             -isystem $(WPAN)/interface/patterns/ble_thread/tl \
             -isystem $(WPAN)/utilities -isystem $(SDK)/Utilities/lpm/tiny_lpm \
             -isystem $(SDK)/Utilities/sequencer
COMMONF   := $(ARCH) -std=gnu11 -Os -g3 -ffunction-sections -fdata-sections -MMD -MP $(DEFS) $(INCS)
TEMPWARN  := -Wall -Wextra -Werror
VENDWARN  := -Wall -Wno-unused-parameter -Wno-unused-variable -Wno-unused-but-set-variable
LDFLAGS   := $(ARCH) --specs=nano.specs --specs=nosys.specs -T$(LDSCRIPT) -static \
             -Wl,--gc-sections -Wl,--print-memory-usage -Wl,--start-group -lc -lm -Wl,--end-group

VARIANT   ?=
VARIANTS  := fixture live
PROJECT   := temperature_wb55_cpu1

.PHONY: all clean integrate size $(VARIANTS)
all: integrate
	$(MAKE) $(if $(VARIANT),$(VARIANT),$(VARIANTS))

integrate: $(PROJ)/INTEGRATION.json
$(PROJ)/INTEGRATION.json: integrate.py integration_targets.json $(wildcard App/*) $(wildcard ../common/*)
	python3 integrate.py --sdk $(SDK) --out $(PROJ)

objname = $(subst /,_,$(subst $(SDK)/,sdk/,$(subst $(PROJ)/,proj/,$(1))))
VND_SRC := $(HAL_SRC) $(WPAN_SRC) $(UTIL_SRC) $(BSP_SRC) $(TPL_SRC)

# compile_rule(variant, source, warning flags)
define compile_rule
build/$(1)/obj/$(call objname,$(2:.c=.o)): $(2)
	@mkdir -p $$(@D)
	$$(CC) $$(COMMONF) $(3) $$($(1)_DEF) -c $$< -o $$@
endef

define variant_rules
$(1)_DEF := $(if $(filter live,$(1)),-DTEMP_VARIANT_LIVE,)
$(1)_OBJ := $(foreach f,$(TEMP_SRC) $(VND_SRC),build/$(1)/obj/$(call objname,$(f:.c=.o))) \
            build/$(1)/obj/startup.o

$(1): build/$(1)/$(PROJECT).elf build/$(1)/$(PROJECT).bin build/$(1)/$(PROJECT).hex

build/$(1)/$(PROJECT).elf: $$($(1)_OBJ)
	$$(CC) $$(LDFLAGS) -Wl,-Map=build/$(1)/$(PROJECT).map $$^ -o $$@
build/$(1)/$(PROJECT).bin: build/$(1)/$(PROJECT).elf
	$$(OBJCOPY) -O binary $$< $$@
build/$(1)/$(PROJECT).hex: build/$(1)/$(PROJECT).elf
	$$(OBJCOPY) -O ihex $$< $$@
build/$(1)/obj/startup.o: $(ASM_SRC)
	@mkdir -p $$(@D)
	$$(CC) $$(ARCH) -x assembler-with-cpp -c $$< -o $$@
endef

$(foreach v,$(VARIANTS),$(eval $(call variant_rules,$(v))))
$(foreach v,$(VARIANTS),$(foreach f,$(TEMP_SRC),$(eval $(call compile_rule,$(v),$(f),$$(TEMPWARN)))))
$(foreach v,$(VARIANTS),$(foreach f,$(VND_SRC),$(eval $(call compile_rule,$(v),$(f),$$(VENDWARN)))))

size:
	@for v in $(VARIANTS); do test -f build/$$v/$(PROJECT).elf && $(SIZE) build/$$v/$(PROJECT).elf; done

clean:
	rm -rf build

-include $(wildcard build/*/obj/*.d)
