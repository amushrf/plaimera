# Codex implementation brief: STM32F407G-DISC1 BLE 4.x temperature over SPI

Build a small, bare-metal temperature transmitter using STM32Cube HAL and ST's BlueNRG-MS middleware. Read one real SPI temperature sensor once per second. Expose its value through one BLE characteristic with Read and Notify properties.

**Main board:** STM32F407G-DISC1, containing the STM32F407VGT6. Connect the X-NUCLEO-IDB05A1 BLE board using jumper wires and connect a TMP125 temperature-sensor breakout to SPI2. The BLE board and sensor remain reference choices; the TMP125 driver below is specific to that sensor.

**Scope:** STM32F4 and BLE 4.x only. No migration, STM32WB55, IPCC, RTOS, UART bridge, cloud, motion sensors, or simulated measurements.

**Use with Codex:** “Read this file and implement the described STM32F407 project. Preserve the STM32Cube-generated board support and follow the pinned middleware interfaces.”

## 1. What to build

| Item | Choice |
| --- | --- |
| MCU board | STM32F407G-DISC1 Discovery, STM32F407VGT6 |
| BLE radio | X-NUCLEO-IDB05A1, SPBTLE-RF / BlueNRG-MS, BLE 4.1 |
| Temperature sensor | TMP125, powered from the Discovery board's `3V` output |
| Radio interface | SPI1, plus chip select, reset, and IRQ |
| Sensor interface | SPI2, plus a separate chip select |
| Application | Bare-metal C, one main loop |
| Wireless name | `F4-T` |
| Sample interval | 1,000 ms |
| Payload | Two bytes, signed little-endian integer, degrees Celsius × 100 |
| Receiver | Any BLE GATT client that can read a custom characteristic and subscribe to notifications |

There are **two SPI connections**: STM32F4 to the temperature sensor, and STM32F4 to the BLE radio. STM32F4 itself has no BLE radio. Separate SPI peripherals keep radio interrupt handling independent of sensor transactions.

ST identifies the IDB05A1 as a BLE 4.1 BlueNRG-MS board. It is a legacy board, currently marked NRND; this configuration is intended for the requested BLE 4.x experiment. [ST board documentation](https://www.st.com/en/evaluation-tools/x-nucleo-idb05a1.html)

## 2. Software foundation

Use STM32CubeMX for STM32F407 configuration, STM32CubeIDE for building/debugging, and STM32CubeProgrammer for flashing and restoring a saved binary. Use the STM32CubeF4 HAL package selected by CubeMX, and record its version.

Pin **X-CUBE-BLE1 v6.2.2**, commit `d59ea46b0686519151d8d64df5b19233769fef2b`, for the middleware interfaces used here:

```bash
git clone --depth 1 --branch v6.2.2 https://github.com/STMicroelectronics/x-cube-ble1.git vendor/X-CUBE-BLE1
git -C vendor/X-CUBE-BLE1 rev-parse HEAD
```

The pinned repository contains an L476 example. **Create a native F407 project; do not import that example's startup code, linker script, HAL, or board project.** Reuse its MCU-independent BLE middleware and SPI transport source as specified below. The current repository also advertises an L476 example, so cloning the latest branch is not a ready-made F407 project. [Pinned ST repository](https://github.com/STMicroelectronics/x-cube-ble1/tree/v6.2.2), [current ST repository](https://github.com/STMicroelectronics/x-cube-ble1)

### Source files to compile

Add these files from `vendor/X-CUBE-BLE1/Middlewares/ST/BlueNRG-MS/`:

```text
hci/hci_le.c
hci/hci_tl_patterns/Basic/hci_tl.c
hci/controller/bluenrg_gap_aci.c
hci/controller/bluenrg_gatt_aci.c
hci/controller/bluenrg_hal_aci.c
utils/ble_list.c
```

Add these include directories:

```text
Core/Inc
vendor/X-CUBE-BLE1/Middlewares/ST/BlueNRG-MS/includes
vendor/X-CUBE-BLE1/Middlewares/ST/BlueNRG-MS/hci/hci_tl_patterns/Basic
vendor/X-CUBE-BLE1/Middlewares/ST/BlueNRG-MS/utils
```

Copy this ST file to `Core/Src/hci_tl_interface.c`, retaining its copyright header and applicable license:

```text
Projects/NUCLEO-L476RG/Applications/SensorDemo_BLESensor-App/Src/hci_tl_interface.c
```

Make only these small integration edits to the copied file:

1. Replace `#include "RTE_Components.h"` with `#include "main.h"`.
2. Initialize the bus callback structure with `tHciIO fops = {0};`.
3. Replace `__HAL_RCC_GPIOA_CLK_ENABLE()` with `__HAL_RCC_GPIOE_CLK_ENABLE()`; the radio's control signals use port E.
4. Replace every `hexti0` identifier with `hexti2`, every `EXTI_LINE_0` with `EXTI_LINE_2`, and every `EXTI0_IRQn` with `EXTI2_IRQn` in this copied file.
5. Set the resulting priority call to `HAL_NVIC_SetPriority(EXTI2_IRQn, 1, 0);`. Keep the HAL tick at priority 0, so SPI timeouts can advance during radio interrupts.

Use the F407 interface header and bus wrappers in section 4. They satisfy the transport's BSP dependencies. Do not compile the L476 BSP bus source, the old `stm32_bluenrg_ble.c` transport, the transport templates, or the original SensorDemo application alongside this application.

This retains ST's BlueNRG SPI framing, readiness exchange, event reads, and reset timing. A raw `HAL_SPI_Transmit()` call alone does not implement the radio protocol. [ST SPI transport source](https://github.com/STMicroelectronics/x-cube-ble1/blob/v6.2.2/Projects/NUCLEO-L476RG/Applications/SensorDemo_BLESensor-App/Src/hci_tl_interface.c)

## 3. Wiring and STM32Cube configuration

### BlueNRG-MS expansion board

Connect the IDB05A1 with short jumper wires; its Nucleo/Arduino connector layout does not stack directly onto the Discovery headers. The table assumes the IDB05A1's default SCK/CS/IRQ resistor routing. `D3`, `D12`, and similar names refer to Arduino connector positions on the **IDB05A1**, not Discovery MCU pin numbers. [ST IDB05A1 schematic](https://www.st.com/resource/en/schematic_pack/x-nucleo-idb05a1_schematic.pdf)

| Signal | Discovery pin / header | IDB05A1 connection | Configuration |
| --- | --- | --- | --- |
| BlueNRG SCK | PB3 / P2-28 | D3 / SPI clock | SPI1_SCK, AF5 |
| BlueNRG MISO | PB4 / P2-25 | D12 / MISO | SPI1_MISO, AF5 |
| BlueNRG MOSI | PB5 / P2-26 | D11 / MOSI | SPI1_MOSI, AF5 |
| BlueNRG CS | PE4 / P2-13 | A1 / radio CS | Output, initially high |
| BlueNRG RESETN | PE5 / P2-14 | D7 / radio RESETN | Output, initially high |
| BlueNRG IRQ | PE2 / P2-15 | A0 / radio IRQ | Input; transport configures rising-edge EXTI2 |
| Power | Discovery `3V` output | IDB05A1 `3V3` supply input | Common low-voltage supply |
| Ground | Discovery GND | IDB05A1 GND | Common ground |
| EEPROM deselect | Discovery `3V` output | D8 / EEPROM CS | Hold high; no MCU GPIO needed |

The selected Discovery pins are exposed on its extension headers. Use **Serial Wire** debug with all trace disabled, freeing PB3/PB4 and PE2/PE4/PE5. Verify connector orientation against the board markings. [ST UM1472, pin-assignment table](https://www.st.com/resource/en/user_manual/um1472-discovery-kit-with-stm32f407vg-mcu-stmicroelectronics.pdf)

The radio's SPI signals use PB3/PB4/PB5 to avoid PA5/PA6/PA7, which connect to the onboard accelerometer. IRQ uses PE2 to avoid the PA0 user button. PA9 connects to USB VBUS circuitry and is not used as an output here. [ST Discovery schematic](https://www.st.com/resource/en/schematic_pack/mb997-f407vgt6-e01_schematic.pdf)

### TMP125 sensor

Use a breakout that accepts the Discovery board's 3 V supply, or a correctly assembled SOT-23-6 adapter, with a 100 nF bypass capacitor between sensor supply and ground. Connect by signal name; check the breakout's labels and package orientation. The TMP125's supply range includes 3 V.

| TMP125 signal | STM32F407 connection |
| --- | --- |
| V+ | Discovery `3V` output |
| GND | GND |
| SCK | PB13 / P1-37, SPI2_SCK, AF5 |
| SO | PB14 / P1-38, SPI2_MISO, AF5 |
| SI | PB15 / P1-39, SPI2_MOSI, AF5 |
| CS | PB12 / P1-36, GPIO output, initially high; Cube label `TEMP_CS` |

Power the Discovery through its ST-LINK USB connector. Use the header labelled `3V` to power the two external devices, and keep their combined load within the board manual's 100 mA limit. [ST UM1472, power supply and extension connectors](https://www.st.com/resource/en/user_manual/um1472-discovery-kit-with-stm32f407vg-mcu-stmicroelectronics.pdf)

The TMP125 returns temperature in bits D14:D5 of a 16-clock transfer. The ten-bit value is signed, with 0.25 °C per count. D15 is zero; D4:D0 repeat D5. Sending two zero bytes keeps its shutdown control inactive. Wait at least 150 ms after power-up before the first sample. [TI TMP125 datasheet, pages 5–7](https://www.ti.com/lit/gpn/TMP125)

### CubeMX settings

Create a project for **STM32F407VGT6 / STM32F407G-DISC1**. If Board Selector offers default peripheral initialization, decline it and enable only the GPIO, SPI, and debug functions below. Let Cube generate startup, clock initialization, GPIO, SPI, HAL, and linker files.

| Setting | Value |
| --- | --- |
| Clock | HSI 16 MHz with PLL; SYSCLK 168 MHz, APB1 42 MHz, APB2 84 MHz |
| PLL / bus dividers | PLLM 16, PLLN 336, PLLP 2, PLLQ 7; AHB /1, APB1 /4, APB2 /2 |
| Both SPI peripherals | Full-duplex master, 8-bit, MSB first |
| SPI clock mode | Mode 0: CPOL low, CPHA first edge |
| NSS | Software controlled |
| SPI1 prescaler | 32, giving 2.625 MHz with the clocks above |
| SPI2 prescaler | 64, giving 656.25 kHz with the clocks above |
| TI mode / CRC / DMA | Disabled |
| SPI pin pull resistors | No pull |
| Output CS pins | Set high before normal transactions |
| Radio GPIO | PE4 CS and PE5 RESETN outputs high; PE2 input, transport sets up EXTI2 |
| Other board peripherals | Audio, accelerometer, USB OTG, and Ethernet disabled |
| HAL tick | SysTick, priority 0 |
| Code generation | Generate peripheral initialization in separate `.c/.h` files |

Enable the HAL SPI and EXTI modules. Confirm `stm32f4xx_hal_exti.c` is in the build and `HAL_EXTI_MODULE_ENABLED` is enabled. Keep one definition each of `hspi1` and `hspi2`, in the Cube-generated `spi.c`.

The generated `MX_SPI1_Init()` and `MX_SPI2_Init()` must match these settings. Use `STM32F407xx`, the STM32F407 startup file, and the F407VG linker configuration. Its 1 MiB flash starts at `0x08000000`; ordinary SRAM is 128 KiB at `0x20000000`, while the separate 64 KiB CCM RAM starts at `0x10000000`. Let Cube manage the memory regions, voltage scaling, and flash latency. [ST STM32F407 datasheet](https://www.st.com/resource/en/datasheet/dm00037051.pdf)

## 4. Essential support code

### `Core/Inc/bluenrg_conf.h`

```c
#ifndef BLUENRG_CONF_H
#define BLUENRG_CONF_H
#include "stm32f4xx_hal.h"
#include <string.h>

#define BLE1_DEBUG                 0
#define PRINT_CSV_FORMAT           0
#define HCI_READ_PACKET_SIZE       128
#define HCI_MAX_PAYLOAD_SIZE        128
#define HCI_DEFAULT_TIMEOUT_MS     1000
#define BLUENRG_memcpy             memcpy
#define BLUENRG_memset             memset
#define PRINTF(...)
#define PRINT_CSV(...)
#endif
```

### `Core/Inc/ble_list_utils.h`

```c
#ifndef BLE_LIST_UTILS_H
#define BLE_LIST_UTILS_H
#include "stm32f4xx_hal.h"
#endif
```

### `Core/Inc/hci_tl_interface.h`

```c
#ifndef HCI_TL_INTERFACE_H
#define HCI_TL_INTERFACE_H
#include "stm32f4xx_hal.h"

#define HCI_TL_SPI_EXTI_PORT GPIOE
#define HCI_TL_SPI_EXTI_PIN  GPIO_PIN_2
#define HCI_TL_SPI_EXTI_IRQn EXTI2_IRQn
#define HCI_TL_SPI_IRQ_PORT  GPIOE
#define HCI_TL_SPI_IRQ_PIN   GPIO_PIN_2
#define HCI_TL_SPI_CS_PORT   GPIOE
#define HCI_TL_SPI_CS_PIN    GPIO_PIN_4
#define HCI_TL_RST_PORT      GPIOE
#define HCI_TL_RST_PIN       GPIO_PIN_5

extern EXTI_HandleTypeDef hexti2;
#define H_EXTI_2 hexti2

int32_t BSP_SPI1_Init(void);
int32_t BSP_SPI1_SendRecv(uint8_t *tx, uint8_t *rx, uint16_t size);
int32_t BSP_GetTick(void);
int32_t HCI_TL_SPI_Init(void *config);
int32_t HCI_TL_SPI_DeInit(void);
int32_t HCI_TL_SPI_Reset(void);
int32_t HCI_TL_SPI_Send(uint8_t *buffer, uint16_t size);
int32_t HCI_TL_SPI_Receive(uint8_t *buffer, uint16_t size);
void hci_tl_lowlevel_init(void);
void hci_tl_lowlevel_isr(void);
#endif
```

### `Core/Src/radio_bus.c`

```c
#include "hci_tl_interface.h"
#include "spi.h"

int32_t BSP_SPI1_Init(void)
{
    /* main() has already called Cube's MX_SPI1_Init(). */
    return HAL_SPI_GetState(&hspi1) == HAL_SPI_STATE_READY ? 0 : -1;
}

int32_t BSP_SPI1_SendRecv(uint8_t *tx, uint8_t *rx, uint16_t size)
{
    return HAL_SPI_TransmitReceive(&hspi1, tx, rx, size, 10)
           == HAL_OK ? 0 : -1;
}

int32_t BSP_GetTick(void)
{
    return (int32_t)HAL_GetTick();
}
```

### Radio interrupt in `Core/Src/stm32f4xx_it.c`

Add the include and handler in preserved user-code sections. If an EXTI2 handler already exists, replace its body rather than defining another one.

```c
#include "hci_tl_interface.h"

void EXTI2_IRQHandler(void)
{
    HAL_EXTI_IRQHandler(&hexti2);
}
```

This invokes the callback registered by ST's transport. Do not also call `HAL_GPIO_EXTI_IRQHandler()` for PE2. Configure EXTI line 2 for PE2 only. Without this IRQ path, synchronous HCI commands can time out even when the SPI wiring is correct.

## 5. SPI temperature sensor code

### `Core/Inc/tmp125.h`

```c
#ifndef TMP125_H
#define TMP125_H
#include "stm32f4xx_hal.h"
HAL_StatusTypeDef TMP125_ReadCenti(int16_t *temperature_centi);
#endif
```

### `Core/Src/tmp125.c`

```c
#include "tmp125.h"
#include "main.h"
#include "spi.h"

HAL_StatusTypeDef TMP125_ReadCenti(int16_t *temperature_centi)
{
    uint8_t tx[2] = {0, 0};
    uint8_t rx[2] = {0, 0};
    if (temperature_centi == NULL) return HAL_ERROR;

    HAL_GPIO_WritePin(TEMP_CS_GPIO_Port, TEMP_CS_Pin, GPIO_PIN_RESET);
    HAL_StatusTypeDef status =
        HAL_SPI_TransmitReceive(&hspi2, tx, rx, 2, 10);
    HAL_GPIO_WritePin(TEMP_CS_GPIO_Port, TEMP_CS_Pin, GPIO_PIN_SET);
    if (status != HAL_OK) return status;

    uint16_t raw = ((uint16_t)rx[0] << 8) | rx[1];
    uint16_t repeated = (raw & 0x20u) ? 0x1fu : 0u;
    if ((raw & 0x8000u) || ((raw & 0x1fu) != repeated))
        return HAL_ERROR;

    int16_t quarter_degrees = (int16_t)((raw >> 5) & 0x03ffu);
    if (quarter_degrees & 0x0200) quarter_degrees -= 1024;
    int16_t centi = (int16_t)(quarter_degrees * 25);
    if (centi < -4000 || centi > 12500) return HAL_ERROR;

    *temperature_centi = centi;
    return HAL_OK;
}
```

CS stays low across both bytes and is released on success or failure. Conversion uses integer arithmetic, including correct sign extension for negative temperatures. The payload's 0.01 °C unit does not increase the sensor's 0.25 °C resolution or its accuracy.

## 6. Minimal BLE application

The UUIDs below are application-specific. No standard temperature profile is claimed.

| Purpose | UUID |
| --- | --- |
| Service | `12345678-1234-5678-1234-56789abcdef0` |
| Temperature characteristic | `12345678-1234-5678-1234-56789abcdef1` |

### `Core/Inc/ble_temperature.h`

```c
#ifndef BLE_TEMPERATURE_H
#define BLE_TEMPERATURE_H
#include <stdint.h>

uint8_t BLE_Temperature_Init(int16_t initial_centi);
void BLE_Temperature_Process(void);
extern volatile int16_t last_temperature_centi;
extern volatile uint32_t sensor_errors;
extern volatile uint32_t ble_errors;
extern volatile uint8_t last_ble_error;
#endif
```

### `Core/Src/ble_temperature.c`

```c
#include "ble_temperature.h"
#include "main.h"
#include "tmp125.h"
#include "hci.h"
#include "hci_le.h"
#include "hci_const.h"
#include "hci_tl.h"
#include "link_layer.h"
#include "bluenrg_gap.h"
#include "bluenrg_gap_aci.h"
#include "bluenrg_gatt_aci.h"
#include "bluenrg_gatt_server.h"
#include "bluenrg_hal_aci.h"

static uint16_t service_handle, temperature_handle;
static uint8_t advertise_pending;
static uint32_t last_sample_ms, last_advertise_ms;

volatile int16_t last_temperature_centi;
volatile uint32_t sensor_errors, ble_errors;
volatile uint8_t last_ble_error;

/* BlueNRG takes 128-bit UUIDs least-significant byte first. */
static const uint8_t service_uuid[16] = {
    0xf0,0xde,0xbc,0x9a,0x78,0x56,0x34,0x12,
    0x78,0x56,0x34,0x12,0x78,0x56,0x34,0x12
};
static const uint8_t temperature_uuid[16] = {
    0xf1,0xde,0xbc,0x9a,0x78,0x56,0x34,0x12,
    0x78,0x56,0x34,0x12,0x78,0x56,0x34,0x12
};

static uint8_t PublishTemperature(int16_t centi)
{
    uint16_t bits = (uint16_t)centi;
    uint8_t value[2] = {(uint8_t)bits, (uint8_t)(bits >> 8)};
    return aci_gatt_update_char_value(service_handle, temperature_handle,
                                      0, sizeof(value), value);
}

static uint8_t StartAdvertising(void)
{
    const char name[] = {AD_TYPE_COMPLETE_LOCAL_NAME, 'F','4','-','T'};
    uint8_t services[17] = {AD_TYPE_128_BIT_SERV_UUID_CMPLT_LIST};
    memcpy(&services[1], service_uuid, sizeof(service_uuid));
    return aci_gap_set_discoverable(ADV_IND, 0x00a0, 0x00f0,
        STATIC_RANDOM_ADDR, NO_WHITE_LIST_USE,
        sizeof(name), name, sizeof(services), services, 0, 0);
}

static void OnHciEvent(void *data)
{
    hci_uart_pckt *packet = data;
    if (packet->type != HCI_EVENT_PKT) return;
    hci_event_pckt *event = (void *)packet->data;

    if (event->evt == EVT_DISCONN_COMPLETE) {
        advertise_pending = 1;
    } else if (event->evt == EVT_LE_META_EVENT) {
        evt_le_meta_event *meta = (void *)event->data;
        if (meta->subevent == EVT_LE_CONN_COMPLETE) {
            evt_le_connection_complete *connection = (void *)meta->data;
            advertise_pending = connection->status != BLE_STATUS_SUCCESS;
        }
    }
    /* Issue new ACI commands from Process(), outside this callback. */
}

uint8_t BLE_Temperature_Init(int16_t initial_centi)
{
    uint8_t status, address_len = 0, address[6] = {0};
    uint16_t gap_service, name_handle, appearance_handle;
    const uint8_t name[] = {'F','4','-','T'};

    hci_init(OnHciEvent, NULL);
    status = hci_reset();
    if (status != BLE_STATUS_SUCCESS) return status;
    HAL_Delay(100);

    /* Use the static random address already supplied by the radio. */
    status = aci_hal_read_config_data(CONFIG_DATA_RANDOM_ADDRESS,
                                      sizeof(address), &address_len, address);
    if (status != BLE_STATUS_SUCCESS) return status;
    if (address_len != 6 || (address[5] & 0xc0u) != 0xc0u)
        return BLE_STATUS_ERROR;

    status = aci_gatt_init();
    if (status != BLE_STATUS_SUCCESS) return status;
    status = aci_gap_init_IDB05A1(GAP_PERIPHERAL_ROLE_IDB05A1, 0,
                                 sizeof(name), &gap_service,
                                 &name_handle, &appearance_handle);
    if (status != BLE_STATUS_SUCCESS) return status;
    status = aci_gatt_update_char_value(gap_service, name_handle,
                                        0, sizeof(name), name);
    if (status != BLE_STATUS_SUCCESS) return status;

    /* Four records: service, characteristic declaration, value, CCCD. */
    status = aci_gatt_add_serv(UUID_TYPE_128, service_uuid,
                               PRIMARY_SERVICE, 4, &service_handle);
    if (status != BLE_STATUS_SUCCESS) return status;
    status = aci_gatt_add_char(service_handle, UUID_TYPE_128,
        temperature_uuid, 2, CHAR_PROP_READ | CHAR_PROP_NOTIFY,
        ATTR_PERMISSION_NONE, GATT_DONT_NOTIFY_EVENTS, 16,
        CHAR_VALUE_LEN_CONSTANT, &temperature_handle);
    if (status != BLE_STATUS_SUCCESS) return status;

    status = PublishTemperature(initial_centi);
    if (status != BLE_STATUS_SUCCESS) return status;
    last_temperature_centi = initial_centi;
    last_sample_ms = HAL_GetTick();
    last_advertise_ms = HAL_GetTick() - 1000u;
    advertise_pending = 1;
    return BLE_STATUS_SUCCESS;
}

void BLE_Temperature_Process(void)
{
    hci_user_evt_proc();
    uint32_t now = HAL_GetTick();

    if (advertise_pending && (uint32_t)(now - last_advertise_ms) >= 1000u) {
        last_advertise_ms = now;
        uint8_t status = StartAdvertising();
        last_ble_error = status;
        if (status == BLE_STATUS_SUCCESS) advertise_pending = 0;
        else ++ble_errors;
    }

    if ((uint32_t)(now - last_sample_ms) < 1000u) return;
    last_sample_ms = now;

    int16_t centi;
    if (TMP125_ReadCenti(&centi) != HAL_OK) {
        ++sensor_errors;
        return;
    }

    last_temperature_centi = centi;
    last_ble_error = PublishTemperature(centi);
    if (last_ble_error != BLE_STATUS_SUCCESS) ++ble_errors;
}
```

The radio automatically manages its CCCD and sends notifications when the client subscribes. `GATT_DONT_NOTIFY_EVENTS` suppresses application-level GATT callbacks; it does **not** disable the characteristic's wireless notifications. Updating while unsubscribed still updates the value available to Read. No manual read-permit response is needed with this event mask. [ST GATT API](https://github.com/STMicroelectronics/x-cube-ble1/blob/v6.2.2/Middlewares/ST/BlueNRG-MS/includes/bluenrg_gatt_aci.h)

`F4-T` keeps the advertising payload within 31 bytes when ST adds flags and TX power: 6 bytes for name, 18 for the service UUID, and 6 for flags/power, totaling 30. The last two zero arguments omit the optional advertised connection-interval range. The advertising interval is 100–150 ms. [ST GAP API](https://github.com/STMicroelectronics/x-cube-ble1/blob/v6.2.2/Middlewares/ST/BlueNRG-MS/includes/bluenrg_gap_aci.h)

This simple demo uses open GATT access. Pairing is not required to read or subscribe. Failed sensor reads skip the update; failed BLE updates increment a counter and the next sample is attempted one second later. No unbounded application retry loop is used.

## 7. Main-loop integration

Keep Cube's `SystemClock_Config()`, generated initialization functions, startup code, and `Error_Handler()`. Add the includes and application calls in preserved user-code sections. This shows the complete order of operations, not a replacement for Cube's generated clock and GPIO code.

```c
#include "main.h"
#include "gpio.h"
#include "spi.h"
#include "tmp125.h"
#include "ble_temperature.h"

int main(void)
{
    HAL_Init();
    SystemClock_Config();
    MX_GPIO_Init();
    MX_SPI1_Init();
    MX_SPI2_Init();

    HAL_Delay(150);
    int16_t initial_centi;
    if (TMP125_ReadCenti(&initial_centi) != HAL_OK) Error_Handler();
    last_ble_error = BLE_Temperature_Init(initial_centi);
    if (last_ble_error != 0) Error_Handler();

    while (1) {
        BLE_Temperature_Process();
        HAL_Delay(1);
    }
}
```

Keep the main loop responsive. A one-second blocking delay would postpone application event handling; the sample interval is controlled by `HAL_GetTick()` instead.

`hci_init(OnHciEvent, NULL)` uses the pinned transport's default configuration. That `NULL` is not sensor data and does not mean an empty temperature transmission.

## 8. Build, flash, and try it

1. Build in STM32CubeIDE. Resolve duplicate source files or missing include paths before changing the sample logic.
2. Connect the Discovery's ST-LINK USB port, keep both CN3 jumpers fitted for onboard programming, and flash the STM32F407. Leave the BlueNRG radio's existing BLE stack firmware in place.
3. Scan from a BLE GATT client and connect to `F4-T`. The receiver needs BLE support, not Bluetooth Classic-only support.
4. Discover the service ending in `def0` and characteristic ending in `def1`.
5. Read the characteristic. Interpret its two bytes as a signed little-endian integer and divide by 100.
6. Enable notifications through the client. If editing the CCCD directly, write `01 00` to enable and `00 00` to disable.
7. Gently warm the sensor and verify the value changes. Disconnect, scan, reconnect, and subscribe again.

Useful decoding examples:

| TMP125 SPI bytes | BLE value bytes | Temperature |
| --- | --- | --- |
| `0C 80` | `C4 09` | 25.00 °C |
| `0C BF` | `DD 09` | 25.25 °C |
| `00 00` | `00 00` | 0.00 °C |
| `7F FF` | `E7 FF` | −0.25 °C |
| `7B 00` | `18 FC` | −10.00 °C |

Optional desktop decoding, using only Python's standard library:

```python
payload = bytes.fromhex("C4 09")
print(int.from_bytes(payload, byteorder="little", signed=True) / 100)
# 25.0
```

## 9. STM32Cube backup and recovery

Keep a clean copy of the generated F407 project before adding the application. After the first successful hardware run, save the working project, `.ioc`, middleware version/commit, and firmware output together.

| Save | Purpose |
| --- | --- |
| `.ioc` and IDE project files | Reopen the same pin, clock, and build configuration |
| Application source and pinned vendor files | Reproduce the build |
| `.elf` | Debug the exact firmware |
| `.bin` or `.hex` | Restore the working firmware |
| Build log and short hardware notes | Record software versions, board routing, and observed behavior |

Enable binary/HEX output in the project's build settings if needed. To restore, connect STM32CubeProgrammer over SWD, select the saved file, program and verify it, then reset. A raw `.bin` for this ordinary F407 application starts at `0x08000000`; HEX files carry their own addresses. [STM32CubeProgrammer](https://www.st.com/en/development-tools/stm32cubeprog.html)

The [official X-CUBE-BLE1 package](https://www.st.com/en/embedded-software/x-cube-ble1.html) remains the vendor reference and fallback download. Keep vendor versions consistent instead of mixing headers from different releases.

## 10. Checks Codex must perform

| Check | Passing evidence |
| --- | --- |
| Target | STM32F407 startup, HAL, linker script, and device define; no other MCU application files |
| Build | Successful ARM build with one SPI1/SPI2 handle and one EXTI2 handler |
| Board wiring | Jumper-connected BLE board; radio PB3/PB4/PB5, CS PE4, reset PE5, IRQ PE2; sensor PB12–PB15 |
| Sensor conversion | Positive, zero, and negative vectors in section 8 decode correctly |
| Sensor wiring | Stable plausible reading that responds to gentle warming |
| Radio | HCI initialization succeeds; `F4-T` appears in a scan |
| GATT | One custom temperature characteristic; two-byte reads work |
| Notifications | Approximately one update per second after subscription |
| Reconnect | Device advertises again and can be read after reconnection |
| Errors | Sensor and BLE failures are counted; failed samples are not published as zero |
| Backup | Saved firmware can be programmed and verified through ST-LINK |

Use the debugger to watch `last_temperature_centi`, `sensor_errors`, `ble_errors`, and `last_ble_error`. An HCI timeout usually calls for checking IRQ routing, the EXTI handler, CS, reset, or SPI pins before changing GATT code.

**Practical limits:** A disconnected sensor with MISO held low can resemble a valid zero reading; the TMP125 frame has no device identity or CRC. The warm-response check is therefore necessary. After a sensor error, a BLE Read may return the last successfully published value; this minimal payload has no freshness field. A failed notification is counted, and a later sample replaces it.

**Validation status of this document:** Ten application/transport/middleware C files passed host syntax checks using the pinned ST headers and HAL stubs. Executed checks passed for eight temperature-to-BLE byte vectors, four invalid sensor frames, SPI timeout handling, CS release, and a null output argument. These checks do not validate the radio or the real HAL. Hardware operation and a full STM32Cube ARM build remain unverified; this file is an implementation guide with application code, not a prebuilt firmware image.

Finish with the source project, its Cube configuration, a successful build log if a toolchain is available, and the actual hardware results if a board is available. Report unavailable hardware or build tools explicitly. Do not label an unrun check as passed.
