# Builds build/uart.elf and build/uart.hex for the board whose Makefile includes this file.
VENDOR ?= $(if $(wildcard ../../vendor),../../vendor,../../artifacts)
PREFIX ?= arm-none-eabi-
CC     := $(PREFIX)gcc
HAL    := $(VENDOR)/$(FAMILY)_hal_driver
DEV    := $(VENDOR)/$(DEVICE)
CORE   := $(VENDOR)/STM32CubeF4/Drivers/CMSIS/Include
TPL    := $(DEV)/Source/Templates

PROJECT := main.c app.c uart_port.c
SDK     := $(FAMILY)_hal.c $(PARTS:%=$(FAMILY)_hal_%.c) system_$(FAMILY).c $(STARTUP)
OBJECTS := $(addprefix build/,$(addsuffix .o,$(basename $(PROJECT) $(SDK))))
vpath %.c . ../common $(HAL)/Src $(TPL)
vpath %.s $(TPL)/gcc

FLAGS := -mcpu=cortex-m4 -mthumb -mfpu=fpv4-sp-d16 -mfloat-abi=hard -std=gnu11 -Os -g \
         -ffunction-sections -fdata-sections -DUSE_HAL_DRIVER -D$(CHIP) -DHAL_HEADER='"$(FAMILY)_hal.h"' \
         -I../common -isystem build -isystem $(HAL)/Inc -isystem $(DEV)/Include -isystem $(CORE)

build/uart.elf: $(OBJECTS) ../common/flash.ld
	$(CC) $(FLAGS) $(OBJECTS) --specs=nano.specs -nostartfiles -T../common/flash.ld -Wl,--gc-sections -Wl,-Map=build/uart.map -o $@
	$(PREFIX)objcopy -O ihex $@ build/uart.hex

$(addprefix build/,$(PROJECT:.c=.o)): WARN := -Wall -Wextra -Werror
$(OBJECTS): build/$(FAMILY)_hal_conf.h $(wildcard ../common/*.h)
build/%.o: %.c
	$(CC) $(FLAGS) $(or $(WARN),-w) -c $< -o $@
build/%.o: %.s
	$(CC) $(FLAGS) -c $< -o $@

# ST's own template, unchanged: it names the driver modules to include.
build/$(FAMILY)_hal_conf.h:
	@test -d $(HAL) || { echo "BLOCKED: $(HAL) missing; run python -m plaimera fetch"; exit 2; }
	mkdir -p build
	cp $(HAL)/Inc/$(FAMILY)_hal_conf_template.h $@

clean:
	rm -rf build
.PHONY: clean
