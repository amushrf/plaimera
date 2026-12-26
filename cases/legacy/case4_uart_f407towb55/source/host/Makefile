# Host checks: make build/harness_f407_fixture build/harness_wb55_fixture
VENDOR ?= $(if $(wildcard ../../vendor),../../vendor,../../artifacts)
SAN    ?= -fsanitize=address,undefined -fno-sanitize-recover=all
CORE   := $(VENDOR)/STM32CubeF4/Drivers/CMSIS/Include

%f407_fixture: CHIP   := STM32F407xx
%f407_fixture: FAMILY := stm32f4xx
%f407_fixture: DEV    := $(VENDOR)/cmsis_device_f4
%f407_fixture: PARTS  := rcc rcc_ex gpio dma uart
%wb55_fixture: CHIP   := STM32WB55xx
%wb55_fixture: FAMILY := stm32wbxx
%wb55_fixture: DEV    := $(VENDOR)/cmsis_device_wb
%wb55_fixture: PARTS  := rcc rcc_ex gpio dma uart uart_ex

HAL     = $(VENDOR)/$(FAMILY)_hal_driver
HEADERS = -DUSE_HAL_DRIVER -D$(CHIP) -DHAL_HEADER='"$(FAMILY)_hal.h"' -I../common -Ibuild/$* \
          -isystem $(HAL)/Inc -isystem $(DEV)/Include -isystem $(CORE) -include host_cpu.h
FLAGS   = -std=gnu11 -g -O1 -ffunction-sections -fdata-sections $(HEADERS)

build/harness_%_fixture: ../%/uart_port.c ../common/app.c harness.c $(wildcard ../common/*.h *.h)
	mkdir -p build/$*
	cp $(HAL)/Inc/$(FAMILY)_hal_conf_template.h build/$*/$(FAMILY)_hal_conf.h
	for part in $(PARTS); do \
	  $(CC) $(FLAGS) -w -finstrument-functions -c $(HAL)/Src/$(FAMILY)_hal_$$part.c -o build/$*/$$part.o || exit 1; done
	$(CC) $(FLAGS) -w -c $(DEV)/Source/Templates/system_$(FAMILY).c -o build/$*/system.o
	$(CC) $(FLAGS) -Wall -Wextra -Werror $(SAN) $(filter %.c,$^) build/$*/*.o -Wl,--gc-sections -o $@

clean:
	rm -rf build
.PHONY: clean
