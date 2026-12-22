# Host build of the legacy node with the pinned FreeModbus and FreeRTOS kernel.
VENDOR ?= ../../vendor
MB     := $(VENDOR)/freemodbus/modbus
RTOS   := $(VENDOR)/FreeRTOS-Kernel
POSIX  := $(RTOS)/portable/ThirdParty/GCC/Posix
CC     ?= cc
INC := -I. -I../common -Iport -I$(MB)/include -I$(MB)/rtu -I$(MB)/ascii -I$(RTOS)/include -I$(POSIX) -I$(POSIX)/utils
CFLAGS := -std=gnu11 -O1 -g -D_GNU_SOURCE $(INC)
APP := main_host.c modbus_binding.c port/port_host.c ../common/node_app.c
LIB := $(MB)/mb.c $(MB)/rtu/mbrtu.c $(MB)/rtu/mbcrc.c $(MB)/ascii/mbascii.c $(wildcard $(MB)/functions/*.c) \
       $(RTOS)/tasks.c $(RTOS)/queue.c $(RTOS)/list.c $(RTOS)/portable/MemMang/heap_4.c \
       $(POSIX)/port.c $(POSIX)/utils/wait_for_event.c
.PHONY: all clean
all: build/node_legacy
build/node_legacy: $(APP) $(wildcard *.h port/*.h ../common/*.h ../harness/*.h) Makefile
	@test -f $(MB)/mb.c || { echo "BLOCKED: $(MB) missing; run python -m plaimera fetch --case cases/modern/case3_modbus_freertos2zephyr"; exit 2; }
	@mkdir -p build/app build/lib
	@set -e; for f in $(APP); do $(CC) $(CFLAGS) -Wall -Wextra -Werror -c $$f -o build/app/$$(basename $$f .c).o; done
	@set -e; for f in $(LIB); do $(CC) $(CFLAGS) -w -c $$f -o build/lib/$$(basename $$f .c).o; done
	$(CC) build/app/*.o build/lib/*.o -lpthread -o $@
clean:
	rm -rf build
