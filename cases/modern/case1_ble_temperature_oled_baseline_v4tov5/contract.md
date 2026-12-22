# TEMP-1: complete continuous temperature telemetry

The authority is the unchanged original publisher at `cases/modern/case1_ble_temperature_oled_baseline_v4tov5/reference/legacy/Core/Src/ble_temperature.c`, commit `fb85ebc09b9132c9a18a8483651713a9b69d81ea`. M1 is the first regression checkpoint, not the application lifecycle.

| Field | Preserved behavior |
| --- | --- |
| Target naming | Use `CFG_TASK_TEMPERATURE_TICK_ID` for the temperature tick sequencer task. This project convention is shared by both pipelines from V5 onward. |
| Service | `12345678-1234-5678-1234-56789abcdef0` |
| TEMP | `12345678-1234-5678-1234-56789abcdef1`, fixed 2 bytes, Read and Notify |
| Encoding | Signed `int16`, little endian, centidegrees Celsius |
| Acquisition | Initial sample, then every 1000 ms continuously |
| Connection | Acquisition runs disconnected, unsubscribed and after reconnect |
| Subscription | Stack-managed CCCD; no notification while disabled; no bonding in this case |
| Readable state | Latest value successfully accepted by GATT; no zero reset at reconnect |
| Sensor failure | Count and skip this publication; retain last valid value |
| ACI refusal | Count and consume the update; next sample supersedes it |
| Advertising | Name and service UUID; restart after disconnect; all attempts at least 1000 ms apart; indefinite retry |
| Execution context | CPU1 task/main loop; no ACI from interrupts |

The production `live` configuration uses TMP125 over SPI. The `fixture` configuration repeats 25.00, -5.25, 31.25 C indefinitely (`c409`, `f3fd`, `350c`). It is deterministic test injection. There is no GOAL characteristic, dose integration, pot, buzzer or per-connection job.

If initial acquisition or the first TEMP publication fails, startup stops and advertising is withheld, matching the original main program. Runtime sensor errors follow the skip-and-retain policy above.

The shared service has one pending current value with a connection generation. Link transitions discard pending work but retain the stack's current readable value. A refused value is never replayed in a later session. The application does not depend on link callbacks for progress.

`cases/modern/case1_ble_temperature_oled_baseline_v4tov5/contract.json` freezes requirements, scenarios and proposed platform deltas: D1 board name F4-T/WB-T; D2 static-random/public address policy; D3 template advertising interval; D4 the internal characteristic event mask needed for CPU1 CCCD observation. The wire UUIDs, Read/Notify properties and value format are preserved. Rehearsal accepts proposed deltas; physical acceptance requires review of their status.

Host checks cover streaming, update refusal, seven consecutive refusals without terminal fault, advertising retries beyond five failures, rapid reconnect, clock wrap, and 25-day uptime. Portable live-mode tests separately check sensor failures and recovery. Original-source comparison checks complete peer event order and values with only timestamps and the declared board-name difference normalized. An accepted host-model command is not evidence of reception over a radio.

Timing margins are engineering proposals: TEMP period equivalence within approximately 2%, and subscription-to-first-TEMP latency no more than 200 ms slower than the source. Use one median per independently reset episode. Physical fixture windows also validate payload membership, cyclic order, subscription suppression, minimum count and cadence before any phase normalization. Live sensor values need a controlled physical temperature stimulus before numeric source/target equivalence can be claimed.
