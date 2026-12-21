# 04. Host commands

Look up every host command of the FDT: its payload, reply, effect, safety class, hazards and whether the SDK clients implement it.

Public edition of the SDK specification. Statements are marked code (read in the firmware), measured (seen on a device) or vector (covered by the test vectors).

This chapter specifies the commands that a host (the computer or phone talking to the FDT) can send, as the FDT (Force Data Terminal) firmware 1.2.8.0 handles them, from reading the request to building the reply. Everything here is read from the firmware's code unless a row says measured or vector. Sync commands, added in firmware 1.2.8.24, are in section 3.9.

For each of the 47 command codes in the firmware's command list, this chapter gives the request payload, the reply, the effect on the FDT's state, whether that effect survives a reset, the safety class, and whether the SDK clients (the Movetrics client libraries) implement it. It also gives the rules that decide whether a request reaches the command handling at all.

**Before you send anything, check the safety class.** Rows marked **do not send** are dangerous or internal. A general host client must never send them. This edition gives no operating detail for them.

The layout of request and reply frames, the CRC (checksum) and the end marker are not defined here. They are in [Host link framing](03-host-link-framing.md). The 24-byte stream frame is in [Measurement stream](05-measurement-stream.md), and the status and health records are in [Status, health and versions](06-status-health-versions.md). The firmware-update state machine is not part of this edition.

## 1. Scope and reading rules

A request frame has this layout: `FE ED pa da cmd [payload] crc_lo crc_hi 04 04`.

Frame bytes are numbered from zero, in the order they arrive:

| Byte | Meaning |
|---|---|
| 0 and 1 | The header `FE ED` |
| 2 | The platform address `pa` (a platform is a force plate) |
| 3 | The destination or subop `da` (a pad address or a sub-operation; a pad is a sensor board inside a plate) |
| 4 | The command code |
| 5 onwards | The payload. The payload byte `pN` is frame byte `5+N` |

A request of total length `n` has a payload of `n-9` bytes. Replies use the header `BE EF`. An ACK reply confirms a command, and a NACK reply refuses it with an error code.

The tables use these safety classes:

| Safety class | Meaning |
|---|---|
| **Read-only** | The reply is the only effect from the host's point of view. |
| **Configuration** | The command changes state in RAM, which is lost at reset. |
| **Persistent write** | The command writes flash (permanent memory) on the FDT or on a pad. |
| **Destructive** | The FDT resets, its main loop stops, the pads lose power, or a flash sector is erased without a backup. |
| **Firmware update** | The command erases or writes firmware slots. |

The factory-test commands 0x60, 0x61 and 0x63 change RAM state only, so they are in the Configuration class (Table 3.5). They must still not be sent.

The column "SDK" says one of two things:

- **implemented:** the SDK clients send and parse this command.
- **documented only:** followed by the reason why the SDK does not offer it.

The SDK clients implement exactly eight codes: 0x01, 0x05, 0x1C, 0x22, 0x23, 0x26, 0x28 and 0x29 (the last two are the sync commands of section 3.9).

## 2. Dispatch and parse rules

The FDT checks every request before it acts on it. Steps 1 to 10 of Table 2.1 run first, in this order. Step 12 then selects the handler for the command code (the "command switch"). Step 11 runs inside that handler, so it comes after step 12.

**Table 2.1 Checks applied to every request, in order**

| Step | Check | Result on failure | Evidence |
|---|---|---|---|
| 1 | Resync (locating the start of a frame): when bytes 0 and 1 are not `FE ED` and at least nine bytes are present, the parser searches from byte 1 for `FE ED`, which must have nine bytes from its position onward | Parsing continues from the first match | code |
| 2 | At least nine bytes after resync | Silent drop | code |
| 3 | Header is `FE ED` | Silent drop | code |
| 4 | CRC-16/CCITT-FALSE over bytes 2 to n-5 equals the little-endian (low byte first) CRC at n-4 | NACK 9 (CRC), on the source port | vector |
| 5 | Bytes n-2 and n-1 are `04 04` | NACK 7 (unknown command), on the source port | code |
| 6 | Payload length: at least 3 bytes for 0x1C; at least 2 for 0x07, 0x26 and 0x53; at least 1 for 0x12, 0x14, 0x15, 0x31 and 0x34 | NACK 3 (invalid parameter) | code |
| 7 | Platform address below 3 for 0x14, 0x15, 0x52 and 0x53; destination below 3 for 0x52 and 0x53 | NACK 3 | code |
| 8 | Accepted: the command, `pa`, `da` and payload length are stored (latched) | For command byte 0x00 the platform, destination and length fields are still stored and the stored command becomes 0; no command handler matches 0x00 | code |
| 9 | A stored command resets the keep-alive (sleep) counter to zero, before the next check | Not applicable | code |
| 10 | A pad firmware job (the FDT updating its pads) is running and the command is in the pad-disturbing list | NACK 8 (ineffective command) | code |
| 11 | A firmware update is running: 0x01 and 0x11 get NACK 8; 0x1B gets NACK 8; 0x62 gets NACK 3 while streaming or updating | As stated | code |
| 12 | Select the handler for the command code | No handler: NACK 7 | code |

### The pad-disturbing list

These commands would disturb the pads:

- 0x06 GET_FRAME
- 0x1A GET_CURRENT_CONFIG
- 0x31 SET_SERIAL_PARAM
- 0x25 CONTROLLER_RESET
- 0x19 SAVE_CALIBRATION
- 0x52 PADS_GET_FACTORY_GF
- 0x53 PADS_SAVE_FACTORY_GF
- 0x1B SET_TARE
- 0x62 DEBUG_PADS_RESTART

The check in step 10 applies only while a pad firmware job owns the pad bus (the FDT's internal link to the pads). It does not apply while streaming. The firmware therefore accepts a flash write or a pad save during a stream, so **a host stops the stream before such a command**.

### Which port gets the reply

The FDT has two host ports, USB and Bluetooth. It writes each reply to the port that carried the request. The FDT sets the active port to the source port before parsing, so a NACK for a malformed request goes back to the port it came from. A request that the FDT does not store (step 8) restores the previously active port, so a bad frame on one port does not take over the stream from the other.

### The command queue

Requests from both ports wait in a queue of 16 slots, which is full at 15 commands. A request that finds the queue full is counted and dropped with no reply.

The receive splitter, which cuts the incoming bytes into messages, ends a message at the first two consecutive `04` bytes. [Host link framing](03-host-link-framing.md) describes the hazard that this creates for CRC bytes.

### The platform address in replies

Most replies carry the request's `pa`, with these exceptions:

- GET_CURRENT_CONFIG and the firmware-update reply always carry `pa` 0.
- GET_STATUS ignores the request's `pa` and sends one record per address.
- SET_TARE replies carry the target, which is 0xFF for a broadcast (all plates).
- SET_SERIAL_PARAM with `da` 0 sends its ACK with `pa` 0, not the request's `pa`, because the ACK encoder receives `da`.

### Lost replies and frames

Each host port has a transmit (TX) ring of 4096 bytes. A reply that finds the TX ring full waits up to 50 ms for it to drain, then is dropped and counted. Stream frames are not retried: a frame that finds the ring full is dropped at once.

### Commands without a reply

These commands send no reply on success: 0x01 and 0x11, 0x06, 0x14, 0x15, 0x26, 0x37 and 0x38, and command 0x00 (Section 3.7). **A host must not wait for an ACK from these.**

## 3. Command table

The tables below group, by function, the 38 command codes that firmware 1.2.8.0 handles ("dispatches"). Each row gives the request payload as payload offsets (`p0`, `p1` and so on), the reply, the effect, the safety class and the SDK value. Replies are listed with their total byte count. Their layouts are in [Host link framing](03-host-link-framing.md) and [Status, health and versions](06-status-health-versions.md).

### 3.1 Stream and session

**Table 3.1 Stream and session commands**

| Code and name | Class | Request payload | Reply | Effect | SDK | Evidence |
|---|---|---|---|---|---|---|
| 0x01 START_STREAM | Configuration | None. `pa` and `da` are not checked, so a START frame with `pa` 0xFF is accepted | None. No ACK | Refused with NACK 8 while a firmware update is running. Looks for the plates again (platform redetection) on every START: when fewer than two plates are known it searches again and, within the first 8 s of uptime, waits for the missing plate. It tares (sets to zero) every detected plate that has had no tare attempt since boot (Section 3.8). Sends two placeholder frames with stamp (frame time) 0, one for platform slot 1 and one for slot 2, whether or not the plate exists (the `pa` byte is 0 until that plate has answered). Clears the means and the queued pad samples (buffered readings) and sets the stream flag. | implemented | vector |
| 0x11 SET_CALIBRATION | Configuration | As 0x01 | As 0x01 | Runs the same code as 0x01, so it starts the stream as well. | documented only: alias of 0x01 | code |
| 0x05 STOP_STREAM | Configuration | None | ACK | Clears the stream flag. The timestamp returns to zero on the next tick of the FDT's timer TIM2. | implemented | vector |
| 0x16 END_CALIBRATION | Configuration | None | ACK | Runs the same code as 0x05. | documented only: alias of 0x05 | code |
| 0x06 GET_FRAME | Read-only (pad link counters change) | None | None | Polls each pad of plates 1 and 2 once. Each poll is a blocking transaction of up to 600 us. The readings update, and the stream reads them later. Refused with NACK 8 during a pad firmware job. A code comment records that extra polls add repeats and raise pad noise. | documented only: no reply, and the stream already polls the pads | code |
| 0x26 KEEP_ALIVE | Configuration | p0 and p1: interval in seconds, u16 little-endian. NACK 3 when the payload is shorter than two bytes | None | Sets the keep-alive (sleep) interval and resets the counter to zero. Interval 0 turns the sleep off in 1.2.8.0. The default is 600 s. The value is held in RAM only: the saved configuration holds baud rates and factors only. The FDT does not sleep while it streams, whatever the interval. | implemented | vector |

### 3.2 Identification, status and queries

**Table 3.2 Identification, status and query commands**

| Code and name | Class | Request payload | Reply | Effect | SDK | Evidence |
|---|---|---|---|---|---|---|
| 0x08 GET_SAMPLING_RATE | Read-only | None | 10 bytes; `sampleRate` u16 little-endian at bytes 4 and 5. The value at boot is 2048 | Reports the stored `sample_rate` only. It is not the stream rate. The stream rate is the sample rate of the filter, set with SET_FILTER 0x1C (Table 3.3). | documented only: query that does not describe the stream rate | code |
| 0x13 GET_CHANNEL_MASK | Read-only | None | 9 bytes; `channelMask` at byte 4. The value at boot is 0xFF | Reports the stored mask. | documented only: query outside the first SDK surface | code |
| 0x18 SET_LAYOUT | Read-only (the name does not match the behaviour) | None | 32 bytes: twelve int16 limits at bytes 4 to 27: forceX +/-2000, forceY +/-2000, forceZ 0 to 8000, moments +/-720. Units are not named in the code. | Sends the limits and changes nothing. | documented only: layout query outside the first SDK surface | code |
| 0x1A GET_CURRENT_CONFIG | Read-only (detected plate types can update) | None | 24 bytes, `pa` 0: `platform_type` of plate 1 at byte 4 and of plate 2 at byte 5 | First runs a blocking transaction to each pad. Then, within the first 8 s of uptime, it waits for a plate that has not answered before it replies (Section 3.8). A pad answer updates the plate type. Refused with NACK 8 during a pad firmware job. | documented only: identification query outside the first SDK surface | code |
| 0x21 RUN_SELF_TEST | Read-only | None | ACK | Sends the ACK and runs no test. The self-test error code 4 is defined and never sent by this code. | documented only: the command runs no test | code |
| 0x22 GET_STATUS | Read-only | None. The request `pa` is ignored | One 86-byte record for address 0, then one for each plate whose type is not PLATFORM_NONE | The record layout and error bits are in [Status, health and versions](06-status-health-versions.md). | implemented | vector |
| 0x23 GET_FW_VERSION | Read-only | None | 38 bytes: `stm32FW` text "1.2.8.0" at byte 4 (15 bytes), `esp32FW` text "000.000.000" at byte 19 (15 bytes). The synthetic transport-test build reports "1.2.8.0-SYN" | In the bootloader (the small program that installs firmware) the same request gets `BOOT-1.0.0.3`. The bootloader ignores other requests except 0x40. | implemented | vector |
| 0x24 GET_SERIAL_NUMBER | Read-only | None | 28 bytes: a 19-character ID at bytes 4 to 22, then NUL. The ID is the base64 of the 12-byte unique ID of the FDT's microcontroller (read from address 0x1FFF7A10), 16 characters, followed by three `0` characters | Changes nothing. | documented only: identification query outside the first SDK surface | code |
| 0x27 GET_PAD_HEALTH | Read-only | None | 120 bytes: link and tare health per pad, and filter fields. The layout is in [Status, health and versions](06-status-health-versions.md). | Changes nothing. | documented only: no vector for the 120-byte reply | code |

### 3.3 Configuration in RAM

**Table 3.3 Configuration commands (RAM state)**

| Code and name | Class | Request payload | Reply | Effect | SDK | Evidence |
|---|---|---|---|---|---|---|
| 0x07 SET_SAMPLING_RATE | Configuration (stored only) | p0 and p1: u16 little-endian. NACK 3 when shorter than two bytes | ACK | Stores `sample_rate`. Only the GET_SAMPLING_RATE reply reads it. The stream rate does not change. | documented only: the stored value has no effect on the stream | code |
| 0x12 SET_CHANNEL_MASK | Configuration (stored only) | p0: mask byte. NACK 3 when there is no payload | ACK | Stores the mask. No other code reads it: the only uses are the store and the GET_CHANNEL_MASK reply. | documented only: no effect on acquisition | code |
| 0x14 INCREASE_VALUE | Configuration | p0: axis, 1 X, 2 Y, 3 Z. NACK 3 when `pa` is 3 or above | None. No ACK | Adds one to the calibration factor of that axis, up to a maximum of 200. Writes a line to USART2 at 115200 baud, which is the FDT's debug port and not a host port. Factors are saved only by 0x19 or by a reset with changes (Section 3.4). Any other axis byte changes nothing and still prints. | documented only: silent RAM step with no reply to confirm | code |
| 0x15 DECREASE_VALUE | Configuration | As 0x14 | None. No ACK | Subtracts one, down to a minimum of 1. | documented only: as 0x14 | code |
| 0x1B SET_TARE | Configuration | None. `pa` 0 or 0xFF selects all plates, and 1 or 2 selects one plate | ACK with the target as `pa`. NACK 1 when the addressed plate does not exist. NACK 2 when a pad gave fewer than 20 of its 40 samples, which fails the plate | Tares the plate: it takes the current reading as zero, so **send it only when the plates are unloaded**. It averages 40 samples per pad at 5 ms spacing, after a warm-up of up to 4 s. The warm-up starts again whenever a cold-booted pad (one starting from power-on) gets its soft reset, so it can last longer than 4 s. It resets the filter state and clears the means and the queued pad samples. Allowed while streaming. A phone client sends it as a broadcast with `pa` 0xFF, only while the stream is live and nothing is being recorded. Refused with NACK 8 during a firmware update or a pad firmware job. | documented only: no vector | code |
| 0x1C SET_FILTER | Configuration | p0: cutoff frequency in hertz, u8; 0 bypasses the filter. p1 and p2: sample rate in samples per second (SPS), u16 little-endian. NACK 3 when shorter than three bytes | ACK, or NACK 3 when the cutoff is not below half the rate or the rate is not positive | Sets a second-order Butterworth low-pass filter for the cutoff and the rate. The rate also sets the stream rate per plate. A new rate restarts the frame grid (the fixed schedule of frame times) and rebuilds the resampling kernel at the next pass ([Measurement stream](05-measurement-stream.md), section 7.5). The grid and the resampler came with 1.2.8.0, a build that has not itself been run on hardware (the same grid has, with firmware 1.2.8.24). Bypass resets the filter state. The default is 50 Hz at 500 sps (1,000 sps from firmware 1.2.8.8). RAM only. The SDK clients wait 100 ms after the ACK before they send START, while the filter state is rebuilt. | implemented (Python `set_rate`, TypeScript `setRate`). The clients send it only to Movetrics firmware 1.2.8.0 and later, because other firmware lines read 0x1C differently | code |
| 0x31 SET_SERIAL_PARAM | Configuration; the new rate reaches the port only after a boot, and only if a flash write ran after the command | See below. | ACK | **Do not send with destination 0:** it changes the USB baud rate at a later boot, and a client that opens USB at 1,500,000 baud is then locked out (see [Transports](02-transports.md), section 2.2). With any non-zero `da`: ACK with the request's `pa`, then the command is forwarded to that address. The pad has no 0x31 handler, so nothing happens there. Refused with NACK 8 during a pad firmware job. | documented only: the link rate changes at a later boot, and only when stored | code |
| 0x33 SERVER_AP_ENABLE | Configuration (no effect) | None | ACK | Acknowledged and ignored. | documented only: no effect | code |
| 0x35 SERVER_BT_ENABLE | Configuration (no effect) | None | ACK | Acknowledged and ignored. | documented only: no effect | code |
| 0x36 SERVER_USB_ENABLE | Configuration (no effect) | None | ACK | Acknowledged and ignored. | documented only: no effect | code |
| 0x34 ANALOG_ENABLE | Configuration | p0: 0 disables and 1 enables the analog outputs. Other values change nothing. NACK 3 when there is no payload | ACK | Sets the analog-output enable flag, which defaults to true. While streaming, the outputs are updated at most about 500 times per second per plate ([Measurement stream](05-measurement-stream.md), section 4.10). This cap came with 1.2.7.0, which has not been run on hardware. | documented only: analog output switch | code |
| 0x37 PRINTOUT_ENABLE | Configuration | None | None | Sets the printout flag. The periodic printout runs only while streaming, and writes to the debug port USART2. | documented only: debug output, not a host reply | code |
| 0x38 PRINTOUT_DISABLE | Configuration | None | None | Clears the printout flag. | documented only: debug output | code |

For 0x31, the payload is p0, a baud code (which selects the rate). Codes outside the range the firmware accepts get NACK 3, as does a request with no payload. This edition does not list the codes, because the command must not be sent with destination 0.

### 3.4 Calibration, flash and reset

Three of these commands are marked **do not send**. 0x52 is not, and its cell describes how it works.

**Table 3.4 Calibration, flash and reset commands**

| Code and name | Class | Reply | Why it is dangerous | SDK | Evidence |
|---|---|---|---|---|---|
| 0x19 SAVE_CALIBRATION | Persistent write | ACK, sent before the write | **Do not send:** writes the FDT's flash (baud rates and calibration factors) and is not refused while streaming. A flash sector erase stalls interrupts. | documented only: the SDK does not write flash | code |
| 0x25 CONTROLLER_RESET | Destructive (reset). Persistent write when values changed | ACK, sent before the reset | **Do not send:** with `da` 0 it saves the configuration and resets the FDT, which ends the stream. With any other `da` it forwards a reset to that address, and a `da` of 0xFF resets every pad on the platform the frame names. It is not refused while streaming. | documented only: resets the FDT and ends the stream | code |
| 0x52 PADS_GET_FACTORY_GF | Read-only on the host side (sends a pad command) | 16 bytes: plate, pad, then the 8 factory gain bytes held in RAM | The plate is the `pa` byte and the pad is the `da` byte. Both must be below 3. The FDT sends 0x52 to the pad, waits 100 ms, then replies with whatever its RAM copy holds, so the reply can be older than the pad's answer. Refused with NACK 8 during a pad firmware job. | documented only: calibration data | code |
| 0x53 PADS_SAVE_FACTORY_GF | Persistent write on the pad | ACK | **Do not send:** it can erase and rewrite a pad's factory-gain flash page with no backup and no read-back. The ACK does not show that the pad's write happened. | documented only: pad flash write without backup | code |

### 3.5 Debug and factory test

These commands are for the factory. A host client must not send any of them.

**Table 3.5 Debug and factory test commands**

| Code and name | Class | Reply | Why it is dangerous | SDK | Evidence |
|---|---|---|---|---|---|
| 0x39 ANALOG_TEST | Destructive | ACK, then no reply ever | **Do not send:** factory test. The FDT answers again only after a reset. | documented only | code |
| 0x60 DEBUG_ADC_CLOCK_DRIVE | Configuration (RAM) | ACK | **Do not send:** a factory test that changes the clock output for the pads' ADCs (analog-to-digital converters). In 1.2.6.5 the one-byte form set the divider to 1, which switched the pads to 8 MHz until reset. | documented only | code |
| 0x61 DEBUG_POLL_TIMING | Configuration (RAM) | ACK | **Do not send:** a factory test that changes the timing of the pad polling. The defaults are 700 us. | documented only | code |
| 0x62 DEBUG_PADS_RESTART | Destructive (pad power or pad reset) | ACK when the pads answer and tare; NACK 2 otherwise | **Do not send:** it switches the pad power off or resets every pad, then detects plates and tares. It is refused with NACK 3 while streaming or updating, and with NACK 8 during a pad firmware job. | documented only | code |
| 0x63 (pad-sample mode switch) | Configuration (RAM) | ACK | **Do not send:** a factory test that switches the pad polling between GET_FRAME and queued samples, RAM only. After a reset, queued samples are on. The command does not check whether a stream is running and has no guard. The effect on the stream is in [Measurement stream](05-measurement-stream.md), section 4.8. Not run on hardware. | documented only | code |

The codes 0x64 to 0x66 are not in the 1.2.8.0 command list and get NACK 7. Treat the whole range 0x60 to 0x66 as debug codes that must not be sent.

### 3.6 Firmware update

**Table 3.6 Firmware update command**

| Code and name | Class | Reply | Why it is dangerous | SDK | Evidence |
|---|---|---|---|---|---|
| 0x40 FIRMWARE_UPDATE | Firmware update | 18 bytes, `pa` 0: subop, status, `value1` u32, `value2` u32 ([Host link framing](03-host-link-framing.md), section 3.11) | **Do not send:** it erases and writes firmware slots. A payload that is not valid base64 gets status 2 in this reply, not a NACK. The update sequence is not part of this edition. | documented only: out of conformance scope | code |

### 3.7 Undispatched codes and 0x00

The command list names nine codes that the firmware does not handle ("undispatched" codes). Each gets NACK 7. The list has 47 codes, of which 38 are dispatched.

**Table 3.7 Undispatched codes and 0x00**

| Code and name | Reply | SDK | Evidence |
|---|---|---|---|
| 0x02 START_ACQ | NACK 7 | not implemented: the firmware refuses it | code |
| 0x03 STOP_ACQ | NACK 7 | not implemented: the firmware refuses it | code |
| 0x04 CLEAR_CACHE | NACK 7 | not implemented: the firmware refuses it | code |
| 0x17 GET_CALIBRATION | NACK 7 | not implemented: the firmware refuses it | code |
| 0x32 SET_WIFI_SSID | NACK 7 | not implemented: the firmware has no Wi-Fi | code |
| 0x50 PADS_CALIBRATION_START | NACK 7 | not implemented: the firmware refuses it | code |
| 0x51 PADS_CALIBRATION_STOP | NACK 7 | not implemented: the firmware refuses it | code |
| 0x54 PADS_GET_CF | NACK 7. The FDT does not dispatch it. The pad has a handler, which the host cannot reach | not implemented | code |
| 0x55 PADS_SAVE_CF | NACK 7. The FDT does not dispatch it. The pad has a handler that saves flash, which the host cannot reach | not implemented | code |
| 0x00 | No reply. A request with code 0x00 stores its fields and matches no command handler | documented only: nothing to implement | code |
| Any other code | NACK 7 | not implemented | code |

### 3.8 Commands that wait for a late plate (1.2.6.6 and later)

Evidence: code, with one measured lab run of 1.2.6.6.

**A host that talks to the FDT right after a boot or a reset has to allow for a wait of up to 8 s.** In 1.2.6.6 and later, two commands can hold the FDT's main loop until 8 s after boot while a plate does not answer:

- GET_CURRENT_CONFIG (0x1A) sends its config transaction to each pad and then waits for late plates before it replies.
- START (0x01) and SET_CALIBRATION (0x11) look for the plates again before they send the placeholder frames. When fewer than two plates are known, the FDT runs a detection sweep (a search for plates) of up to three rounds and then waits for late plates. It then tares every detected plate that has not been tared since boot, whether or not a plate was missing. A failed tare counts as tried.

While fewer than two plates are known and the uptime is below 8000 ms, the wait repeats a one-round detection sweep, with a watchdog refresh (so that the watchdog timer does not reset the FDT). A detection sweep continues until every plate has answered, up to its maximum rounds. After 8 s of uptime nothing waits, so a setup with one plate is delayed only right after a power-on or a reset.

The reason: right after an FDT restart, a plate's pads can need seconds to answer. A configuration query or a START then left that plate out, with its START frame sent as platform 0.

What this means for a host:

1. A GET_CURRENT_CONFIG or START sent within 8 s of a boot, while a plate is missing, can take until 8 s of uptime to complete. The FDT handles no other command meanwhile, because the wait runs inside the command handler.
2. START can tare a plate before the stream starts, and a load on the plate then becomes its zero. A lab run of 1.2.6.6 recorded the first frame 1.30 to 1.31 s after START in a sequence that began with an FDT reset, because the plates were tared before streaming (measured).
3. A plate that is still missing after the wait gets a placeholder frame with `pa` 0 ([Measurement stream](05-measurement-stream.md), Section 6).

In 1.2.6.5 the detection sweep stopped at the first plate found, START gave a missing plate one sweep, and nothing waited. A host then sometimes saw a frame from platform 0 and no data from one plate.

The 1.2.6.6 lab run recorded GET_CURRENT_CONFIG answering in 0.02 s without a reset and in 0.31 s after a host application's reset sequence. In those runs plate 2 answered within 3 s, so the late-plate wait itself did not have to act (measured). The wait has not been seen acting on hardware, and 1.2.8.0 keeps this code and has not been run on hardware.

### 3.9 Sync jack (firmware with sync)

Evidence: code and vectors. A real FDT with the sync jack answered GET_SYNC_MODE (firmware 1.2.8.24, measured); edges on a real FDT are not yet measured.

The sync jack lets the FDT start, stop and mark a recording together with other equipment through electrical signals. FDTs with the analog and sync board have a SYNC IN line (a signal into the FDT) and a SYNC OUT line (a signal out of it). Firmware 1.2.8.24 adds two commands that decide what the FDT does with them. The event frames that these modes produce are in [Measurement stream](05-measurement-stream.md), section 13.

**Ask before you use them.** A host offers sync features only when GET_SYNC_MODE answers. Firmware before 1.2.8.24 and the digital-only FDT, which has no sync jack, answer NACK 7.

**Mode 0 is the behaviour of 1.2.8.23, byte for byte**: SYNC OUT copies SYNC IN, START streams at once, and no frame is added. Movetrics Studio never sends 0x28, so it never leaves mode 0.

| Code and name | Class | Request payload | Reply | Effect | SDK value |
|---|---|---|---|---|---|
| 0x28 SET_SYNC_MODE | Configuration (kept over CONTROLLER_RESET, not over power-on) | p0 to p5, see "SET_SYNC_MODE payload" below. `pa` and `da` are not checked; send 0 | ACK. NACK 3 for no payload, an unknown bit, MASTER_OUT together with PULSE_TRAIN, or a period or width out of range. NACK 8 while a stream runs or a START waits for its trigger. NACK 7 on firmware without sync modes | Stores the mode in RAM and in backup registers that survive an FDT reset, so Studio's tare, which is a CONTROLLER_RESET, does not lose it. A power-on, brown-out, watchdog or reset-pin reset returns to mode 0 (the firmware reads the reset cause, `RCC_CSR`, at boot). Changing the mode resets the debounce and sets SYNC OUT to the new rule at once | implemented (Python `set_sync_mode`, TypeScript `setSyncMode`, MATLAB `setSyncMode`) |
| 0x29 GET_SYNC_MODE | Read-only | None | 26 bytes, see "GET_SYNC_MODE reply" below | Changes nothing. A host also uses it to find out whether the FDT has sync modes | implemented (`get_sync_mode`, `getSyncMode`) |

#### SET_SYNC_MODE payload

p0 is required. p1 to p5 are optional: a missing byte or 0 takes the default.

| Payload byte | Field | Range | Default |
|---|---|---|---|
| p0 | Mode bits (table below) | | |
| p1 and p2 | Pulse period in ms, u16 little-endian | 10 to 60,000 | 1,000 |
| p3 | Pulse width in ms | 1 to 255 and below the period | 5 |
| p4 | SYNC IN debounce in 0.1 ms | | 5 (0.5 ms) |
| p5 | Arm timeout in minutes (how long a START waits for its trigger) | | 30 |

#### GET_SYNC_MODE reply

The reply is 26 bytes. The CRC covers bytes 2 to 21.

| Bytes | Content |
|---|---|
| 0 and 1 | `BE EF` |
| 2 | `pa` |
| 3 | 0x29 |
| 4 | mode |
| 5 and 6 | period, u16 LE (little-endian) |
| 7 | width |
| 8 | debounce |
| 9 | arm timeout |
| 10 | state (bits below) |
| 11 | contract version (1) |
| 12 to 15 | SYNC IN edges, u32 LE |
| 16 to 19 | SYNC OUT edges, u32 LE |
| 20 and 21 | event queue overflows, u16 LE |
| 22 and 23 | CRC |
| 24 and 25 | `04 04` |

State bits:

| Bit | Meaning |
|---|---|
| 0x01 | armed |
| 0x02 | restored after a reset |
| 0x04 | the last backup write read back equal |
| 0x08 | SYNC IN high |
| 0x10 | SYNC OUT high |
| 0x20 | streaming |

#### Mode bits

An edge is a change of a signal from low to high (rising) or from high to low (falling).

| Bit | Name | Effect |
|---|---|---|
| 0x01 | START_ON_RISE | START sends its placeholders as always and arms: the next accepted rising SYNC IN edge starts the stream, so tick 0 of the stream lies within one 0.1 ms tick before the edge (inferred from code). While armed the FDT does not sleep, so the pads stay powered: after a sleep they need about 4.6 s, and an edge would not wake the FDT. STOP, the arm timeout or a reset disarms. A second START re-arms |
| 0x02 | STOP_ON_FALL | An accepted falling SYNC IN edge stops a running stream, as STOP without an ACK. With 0x01 it makes a gate: the FDT records while SYNC IN is high. Each recording needs its own START |
| 0x04 | MASTER_OUT | SYNC OUT is high while the stream runs and low otherwise, instead of copying SYNC IN. It rises when the stream starts and falls at STOP |
| 0x08 | EVENT_FRAMES | Every accepted SYNC IN edge and every SYNC OUT edge the FDT drives becomes a 24-byte event frame in the stream ([Measurement stream](05-measurement-stream.md), section 13). Edges outside a stream are counted (GET_SYNC_MODE) but not sent |
| 0x10 | PULSE_TRAIN | While streaming, SYNC OUT rises at stream ticks 1, 1 + P, 1 + 2P, ... (P is the pulse period) and falls after the pulse width; it is low otherwise. An interrupt drives the pin, so each pulse is late by that interrupt's latency, and each pulse's event frame carries the latency as its offset. Not together with 0x04 |
| 0x20 | SATURATION_EVENTS | An event frame when a plate output reaches the int16 limit or a pad channel clips: one at the start and one at the end of each episode, not one per frame |

#### Debounce

Debounce ignores changes that follow each other too quickly. An edge counts when it changes the last accepted level and comes at least the debounce time after the last accepted edge. A shorter pulse is lost, so use pulses of at least twice the debounce, which is 1 ms at the default. Mode 0 copies SYNC IN to SYNC OUT without debounce, as before.

#### Example

Trigger start with event frames and a 1 s pulse train, all defaults: `FE ED 00 00 28 19 97 88 04 04`.

## 4. Worked frames

Each frame below was computed from the layout in Sections 1 and 2 and the CRC in [Host link framing](03-host-link-framing.md). The KEEP_ALIVE, START and broadcast SET_TARE request frames match the bytes that a known-good phone client writes. The SET_TARE and SET_FILTER frames belong to commands that have no vector.

**Table 4.1 Worked frames**

| Example | Wire bytes (hex) | Field breakdown | CRC input (bytes 2 to n-5) | Evidence |
|---|---|---|---|---|
| KEEP_ALIVE, 600 s, request | `feed00002658023e820404` | FE ED; pa 00; da 00; cmd 26; p0 58, p1 02 (600, u16 little-endian); CRC 3E 82, that is 0x823E; end marker 04 04. No reply. | 00 00 26 58 02 | vector |
| SET_FILTER, 50 Hz at 500 sps, request | `feed00001c32f401643e0404` | cmd 1C; p0 32 (50 Hz); p1 F4, p2 01 (500, u16 little-endian); CRC 64 3E, that is 0x3E64 | 00 00 1C 32 F4 01 | code |
| SET_FILTER, 250 Hz at 500 sps, request (rejected) | `feed00001cfaf40132b10404` | p0 FA (250); the cutoff is not below half of 500, so the reply is NACK 3 | 00 00 1C FA F4 01 | code |
| SET_FILTER, 250 Hz at 500 sps, reply | `beef001c15030059b80404` | pa 00; cmd 1C; nack 15; error 03 00 (u16, 3); CRC 59 B8, that is 0xB859 | 00 1C 15 03 00 | code |
| SET_FILTER, 50 Hz at 500 sps, ACK | `beef001c0644ea0404` | pa 00; cmd 1C; ack 06; CRC 44 EA, that is 0xEA44 | 00 1C 06 | code |
| SET_TARE, plate 1, request | `feed01001bf6580404` | pa 01; da 00; cmd 1B; no payload; CRC F6 58, that is 0x58F6 | 01 00 1B | code |
| SET_TARE, plate 1, ACK | `beef011b06e3440404` | pa 01; cmd 1B; ack 06; CRC E3 44, that is 0x44E3 | 01 1B 06 | code |
| SET_TARE, plate 2, NACK 2 (no response) | `beef021b150200c69e0404` | pa 02; cmd 1B; nack 15; error 02 00; CRC C6 9E, that is 0x9EC6 | 02 1B 15 02 00 | code |
| SET_TARE, broadcast, request as a phone client writes it | `feedff001ba5a00404` | pa FF (all plates); da 00; cmd 1B; no payload; CRC A5 A0, that is 0xA0A5 | FF 00 1B | code |
| SET_TARE, broadcast, ACK | `beefff1b06b0bc0404` | pa FF; cmd 1B; ack 06; CRC B0 BC, that is 0xBCB0 | FF 1B 06 | code |
| GET_FW_VERSION (0x23), request | `feed0000239dd80404` | pa 00; da 00; cmd 23; no payload; CRC 9D D8, that is 0xD89D. The reply is 38 bytes (Table 3.2). | 00 00 23 | vector |
| GET_STATUS (0x22), request | `feed000022bcc80404` | pa 00; da 00; cmd 22; CRC BC C8, that is 0xC8BC | 00 00 22 | vector |
| START (0x01), request as a phone client writes it | `feedffff0121100404` | pa FF; da FF (broadcast); cmd 01; CRC 21 10, that is 0x1021. Accepted, not checked against `pa`. | FF FF 01 | vector |

To test your CRC routine, run it over the ASCII string `123456789`. It must give 0x29B1, the published check value for CRC-16/CCITT-FALSE.

The plate 1 SET_TARE request names the plate in `pa`. A SET_TARE request whose `pa` is 3 to 254, or names a plate that was not detected, gets NACK 1 with that `pa`.

## 5. What a host does with silence

Five cases produce no reply, and a host has to treat them differently.

1. A frame that fails the length or header rules (Table 2.1, steps 2 and 3) is dropped without any reply. The host's request timeout is the only signal.
2. A command with code 0x00 is accepted by the parser, which stores its platform, destination and length fields. No command handler matches it.
3. START and the other silent commands listed in Section 2 reply with nothing even when they succeed.
4. A reply that finds the TX ring full is dropped after 50 ms (Section 2).
5. A request that finds the command queue full is counted and dropped with no reply.

## 9. Command-code registry

This registry lists every command code that the firmware knows, so that no two features use the same code. Codes that are not listed are free.

The Status column uses these terms:

- **released:** present in the released firmware.
- **sync:** in firmware with the sync jack, which a host finds out with GET_SYNC_MODE.
- **stream:** the code byte of a stream frame, not a host command.
- **factory test:** diagnostics for the factory, not for hosts.

Plate address 0xFD is reserved for frames that come from the FDT itself (event frames). Plate addresses 1 to 4 are plates (3 and 4 on firmware with four plates), and 0 is the placeholder of a plate that was not detected.

| Code | Name | Status |
|---|---|---|
| 0x01 | START_STREAM | released |
| 0x02 | START_ACQ | released (not dispatched, NACK 7) |
| 0x03 | STOP_ACQ | released (not dispatched, NACK 7) |
| 0x04 | CLEAR_CACHE | released (not dispatched, NACK 7) |
| 0x05 | STOP_STREAM | released |
| 0x06 | GET_FRAME | released |
| 0x07 | SET_SAMPLING_RATE | released |
| 0x08 | GET_SAMPLING_RATE | released |
| 0x0E | STREAM_EVENT | stream: code of event frames (plate address 0xFD), sync |
| 0x11 | SET_CALIBRATION | released |
| 0x12 | SET_CHANNEL_MASK | released |
| 0x13 | GET_CHANNEL_MASK | released |
| 0x14 | INCREASE_VALUE | released |
| 0x15 | DECREASE_VALUE | released |
| 0x16 | END_CALIBRATION | released |
| 0x17 | GET_CALIBRATION | released (not dispatched, NACK 7) |
| 0x18 | SET_LAYOUT | released |
| 0x19 | SAVE_CALIBRATION | released |
| 0x1A | GET_CURRENT_CONFIG | released |
| 0x1B | SET_TARE | released |
| 0x1C | SET_FILTER | released |
| 0x21 | RUN_SELF_TEST | released |
| 0x22 | GET_STATUS | released |
| 0x23 | GET_FW_VERSION | released |
| 0x24 | GET_SERIAL_NUMBER | released |
| 0x25 | CONTROLLER_RESET | released |
| 0x26 | KEEP_ALIVE | released |
| 0x27 | GET_PAD_HEALTH | released |
| 0x28 | SET_SYNC_MODE | sync |
| 0x29 | GET_SYNC_MODE | sync |
| 0x31 | SET_SERIAL_PARAM | released |
| 0x32 | SET_WIFI_SSID | released (not dispatched, NACK 7) |
| 0x33 | SERVER_AP_ENABLE | released |
| 0x34 | ANALOG_ENABLE | released |
| 0x35 | SERVER_BT_ENABLE | released |
| 0x36 | SERVER_USB_ENABLE | released |
| 0x37 | PRINTOUT_ENABLE | released |
| 0x38 | PRINTOUT_DISABLE | released |
| 0x39 | ANALOG_TEST | released |
| 0x40 | FIRMWARE_UPDATE | released |
| 0x50 | PADS_CALIBRATION_START | released (not dispatched, NACK 7) |
| 0x51 | PADS_CALIBRATION_STOP | released (not dispatched, NACK 7) |
| 0x52 | PADS_GET_FACTORY_GF | released |
| 0x53 | PADS_SAVE_FACTORY_GF | released |
| 0x54 | PADS_GET_CF | released (not dispatched on the host side, NACK 7) |
| 0x55 | PADS_SAVE_CF | released (not dispatched on the host side, NACK 7) |
| 0x60 | DEBUG_ADC_CLOCK_DRIVE | factory test |
| 0x61 | DEBUG_POLL_TIMING | factory test |
| 0x62 | DEBUG_PADS_RESTART | factory test |
| 0x63 | debug: raw pad samples | factory test |
| 0x64 | DEBUG_BATTERY | factory test, 1.2.8.8 and later |
| 0x65 | DEBUG_WAKE | factory test, 1.2.8.12 and later |
| 0x66 | DEBUG_PLATFORM_CAL | factory test, 1.2.8.30 and later (read-only: the calibration records a platform's pads hold; reply 106 bytes, 119 from 1.2.8.32 with the same first fields) |
