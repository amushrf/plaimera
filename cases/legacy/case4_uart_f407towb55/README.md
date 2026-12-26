# Text over a serial port: STM32F407 to STM32WB55

The smallest case that Plaimera migrates from start to finish. The firmware sends one line per second over a UART, for example `T=21.50`. One file moves from the STM32F4 HAL to the STM32WB HAL: [the legacy version](source/f407/uart_port.c), [the starting point](seed/wb55/uart_port.c). The values come from a fixed table, so the example needs no sensor.

| Step | STM32F407G-DISC1 | NUCLEO-WB55RG | Checked by |
| --- | --- | --- | --- |
| `UART_PINS` | Clocks of GPIOA and USART2, TX on PA2 | Clocks of GPIOB and USART1, TX on PB6 | `pins` |
| `UART_SETUP` | 115200 baud, 8N1 | Same settings, two more fields in the structure | `settings` |
| `UART_SEND` | `HAL_UART_Transmit`, gives up after 100 ms | Same call | `lines`, `busy` |

## Run

Needs `make`, a host C compiler and `arm-none-eabi-gcc`.

```bash
python -m plaimera fetch   --case cases/legacy/case4_uart_f407towb55
python -m plaimera migrate --case cases/legacy/case4_uart_f407towb55 --workdir runs/uart-recorded
```

This applies the three patches recorded in the case and ends with `VERIFIED` after about ten seconds. It shows that the loop and the checks work, not that a model can migrate.

For the live model, on a PC with an NVIDIA GPU and Ollama:

```bash
CASE=cases/legacy/case4_uart_f407towb55 PROTOCOL=exploratory OUT=runs/uart bash scripts/pilot_pc.sh
```

The script runs one trial of `llm_only` and one of `graphrag_spl`, then writes both verdicts to `runs/uart/summary.txt`. These are the diagnostic settings, not the two pipelines of the study:

| Setting | What the model is shown |
| --- | --- |
| `llm_only` | The contract and the file to edit. No legacy code. |
| `graphrag_spl` | The same, plus the legacy code, the mappings in `knowledge.json` and passages from the HAL headers. |

If only `graphrag_spl` passes, the missing legacy code may be the whole reason. The gap does not measure Plaimera.

## How a candidate is checked

1. It is cross-compiled with ST's HAL into an image for the board.
2. The [harness](source/host/harness.c) compiles the same file and the same HAL driver for the PC, with ordinary memory at the register addresses. It reads back what the driver wrote and works out which bytes, at which line settings, a PC on the serial line receives.
3. The record must equal the one from the legacy board. A further scenario, never shown during repair, sends bytes that no step used.

## On the boards

The run archive holds the migrated image as `binaries/fixture.hex`. Build the legacy image with `make -C cases/legacy/case4_uart_f407towb55/source/f407`. On the Nucleo, PB6 reaches the ST-LINK serial port through jumper JP5 [13-14] and solder bridge SB39 (UM2819, table 5). The Discovery board does not connect PA2 to its ST-LINK: use a USB serial adapter (UM1472, section 7.3.3). No image of this case has run on a board yet.

## Limits

- No live-model result yet.
- Both sides use HAL drivers of the same vendor. The case tests the migration loop. It says nothing about retrieval and is not part of the paired study.
- Sending only: no receiving, interrupts or DMA.
- The mappings have had no independent review.
