# Modbus RTU sensor node: FreeModbus on FreeRTOS to Zephyr

Test use case 3.3.3 of the thesis draft. The question is whether the pipeline works beyond BLE.

Both images run on the host with their real stacks: FreeModbus 1.6 on the FreeRTOS POSIX port, and Zephyr 4.5.1 on `native_sim` with an emulated UART. A scenario sends RTU frames and compares complete answers, CRC included. The [contract](contract.md) states what must stay the same.

## Run

Needs `cc`, `make`, `cmake`, `ninja` and Python 3.12 or later.

```bash
python -m pip install -r cases/modern/case3_modbus_freertos2zephyr/requirements.txt
python -m plaimera fetch   --case cases/modern/case3_modbus_freertos2zephyr
python -m plaimera plan    --case cases/modern/case3_modbus_freertos2zephyr
python -m plaimera migrate --case cases/modern/case3_modbus_freertos2zephyr --workdir runs/modbus
```

The plan has six mappings and two obligations. The rehearsal uses patches written by the case author and takes nine attempts. One patch keeps the legacy address offset on purpose, so that a repair is exercised.

For a live model use `--protocol exploratory --model-config <pinned model>`. That run is not part of the paired study.

## What differs between the stacks

| Topic | FreeModbus | Zephyr | Handled by |
|---|---|---|---|
| Register address in callbacks | Frame address plus one | Frame address | `INPUT_REGISTERS`, `HOLDING_REGISTERS`, `COILS` |
| Block access | One callback per block | One callback per register | Same |
| Discrete inputs without data | Exception 02 | Exception 01 unless a callback exists | `DISCRETE_INPUTS` |
| Function 08 | Exception 01 | Served by default | `MODBUS_KCONFIG` |
| Serial line | Code | Devicetree node | `MODBUS_DEVICETREE` |
| Rejected block write | Nothing changes | Earlier registers keep the new value | `HOLDING_REGISTERS`: values wait until the whole request is accepted |

## Limits

- The write adapter relies on the system work queue. The build fails if `CONFIG_MODBUS_WORKQUEUE` is on.
- No boards, no RS-485 transceiver, no line timing. The timing stage is declared not applicable.
- No cross builds yet.
- The mappings have one author and no independent review.
- `source/zephyr` holds the author's reference binding. Prompts start from `seed/` and never include it.
