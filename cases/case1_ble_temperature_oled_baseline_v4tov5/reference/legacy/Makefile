PROJECT := STM32F407G-DISC1_BLE_Temperature
BUILD := build
PREFIX ?= arm-none-eabi-
CC := $(PREFIX)gcc
AS := $(PREFIX)gcc
OBJCOPY := $(PREFIX)objcopy

# Point STM32CUBEF4_DIR at the STM32CubeF4 package selected by CubeMX. The
# repository intentionally does not mix a second HAL release into the project.
STM32CUBEF4_DIR ?= Drivers
HAL_DIR := $(STM32CUBEF4_DIR)/STM32F4xx_HAL_Driver
BLE_DIR := vendor/X-CUBE-BLE1/Middlewares/ST/BlueNRG-MS

C_SOURCES := $(wildcard Core/Src/*.c) $(wildcard $(HAL_DIR)/Src/*.c)
C_SOURCES += $(BLE_DIR)/hci/hci_le.c
C_SOURCES += $(BLE_DIR)/hci/hci_tl_patterns/Basic/hci_tl.c
C_SOURCES += $(BLE_DIR)/hci/controller/bluenrg_gap_aci.c
C_SOURCES += $(BLE_DIR)/hci/controller/bluenrg_gatt_aci.c
C_SOURCES += $(BLE_DIR)/hci/controller/bluenrg_hal_aci.c
C_SOURCES += $(BLE_DIR)/utils/ble_list.c
ASM_SOURCES := Drivers/CMSIS/Device/ST/STM32F4xx/Source/Templates/gcc/startup_stm32f407vgtx.s
OBJECTS := $(patsubst %.c,$(BUILD)/%.o,$(C_SOURCES)) $(patsubst %.s,$(BUILD)/%.o,$(ASM_SOURCES))

CPPFLAGS := -DSTM32F407xx -DUSE_HAL_DRIVER -DHSE_VALUE=8000000U
CPPFLAGS += -ICore/Inc -I$(HAL_DIR)/Inc -IDrivers/CMSIS/Include
CPPFLAGS += -IDrivers/CMSIS/Device/ST/STM32F4xx/Include
CPPFLAGS += -I$(BLE_DIR)/includes -I$(BLE_DIR)/hci/hci_tl_patterns/Basic -I$(BLE_DIR)/utils
CFLAGS := -mcpu=cortex-m4 -mthumb -mfpu=fpv4-sp-d16 -mfloat-abi=hard -std=c11 -Wall -Wextra -Werror -ffunction-sections -fdata-sections -Og -g3
ASFLAGS := $(CFLAGS)
LDFLAGS := -mcpu=cortex-m4 -mthumb -mfpu=fpv4-sp-d16 -mfloat-abi=hard --specs=nano.specs --specs=nosys.specs -TSTM32F407VGTx_FLASH.ld -Wl,--gc-sections -Wl,-Map=$(BUILD)/$(PROJECT).map

.PHONY: all clean binary size host-test
all: $(BUILD)/$(PROJECT).elf

$(BUILD)/$(PROJECT).elf: $(OBJECTS) STM32F407VGTx_FLASH.ld
	@mkdir -p $(dir $@)
	$(CC) $(LDFLAGS) $(OBJECTS) -o $@

$(BUILD)/%.o: %.c
	@mkdir -p $(dir $@)
	$(CC) $(CPPFLAGS) $(CFLAGS) -MMD -MP -c $< -o $@

$(BUILD)/%.o: %.s
	@mkdir -p $(dir $@)
	$(AS) $(CPPFLAGS) $(ASFLAGS) -MMD -MP -c $< -o $@

binary: $(BUILD)/$(PROJECT).elf
	$(OBJCOPY) -O ihex $< $(BUILD)/$(PROJECT).hex
	$(OBJCOPY) -O binary $< $(BUILD)/$(PROJECT).bin

size: $(BUILD)/$(PROJECT).elf
	$(PREFIX)size $<

host-test:
	$(MAKE) -C tests/host

clean:
	rm -rf $(BUILD)

-include $(OBJECTS:.o=.d)
