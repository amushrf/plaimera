# MODBUS-1: behavior the migration must keep

The legacy node runs FreeModbus 1.6 on FreeRTOS. The target runs the Modbus subsystem of Zephyr 4.5.1. A client on the serial line must see the same answers from both. `contract.json` is the version the tools read.

| Item | Behavior |
|---|---|
| Link | RTU server, unit 10, 19200 baud, even parity |
| Other unit, wrong CRC | No answer |
| Broadcast | Writes take effect, no answer |
| Input registers 0 to 2 | Temperature (int16, 0.01 degC), status bits, sample count |
| Holding registers 0 to 2 | Sample period (1 to 3600 s), alarm threshold, scratch |
| Coils 0 and 1 | Alarm enable, clear sample count (reads as 0) |
| Address or value not accepted | Exception 02, nothing changes |
| Discrete inputs | Exception 02 |
| Unknown functions, function 08 | Exception 01 |

## Block writes

A block write (function 16) is applied completely or not at all. FreeModbus hands the application the whole block, and the legacy node checks it first. Zephyr hands over one register at a time and stops at the first error, so a direct port would keep the earlier registers. The target therefore holds accepted values back until the server has finished the request. No difference from the legacy node is declared (decision M1).

## Outside this case

- Functions 17 and 23, which FreeModbus answers and Zephyr does not (decision M2).
- Response timing. Both images run in simulated time.
- Real serial hardware and RS-485 driver enable (decision M4).
