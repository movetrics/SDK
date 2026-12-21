# 03. Host link framing: request, reply and stream frames

Build request frames, check replies and read stream frames: byte layouts, the CRC, the end-marker hazard, error codes and parser rules.

Public edition of the SDK specification. Statements are marked code (read in the firmware), measured (seen on a device) or vector (covered by the test vectors).

This chapter describes FDT firmware 1.2.8.0. Its host framing code is the same as in 1.2.6.5. Byte sequences and CRC values were recomputed with CRC-16/CCITT-FALSE in Python, and the worked examples say so. The Python client that uses this framing has streamed from a real FDT (Force Data Terminal) with firmware 1.2.8.24 (measured).

A frame is one complete message of bytes. A host (the computer or phone that talks to the FDT) sends request frames, and the FDT answers with reply frames. Every request and every reply uses the same envelope, in this order:

1. A two-byte header. Requests start with `FE ED`. Replies start with `BE EF`.
2. A platform address (a platform is a force plate) and, in requests, a pad address (a pad is a sensor board inside a plate).
3. A command code.
4. An optional payload (the data that belongs to the command).
5. A CRC-16/CCITT-FALSE checksum over bytes 2 to n-5, where n is the frame length and bytes are numbered from 0.
6. The end marker `04 04`.

The 24-byte stream frame, which carries the measurements, is a reply with command 0x01.

**Watch out for one hazard: the end marker has no escaping.** A CRC byte of 0x04 can therefore close a frame early. The FDT then drops a request without a payload silently, and answers NACK 9 (an error reply meaning "wrong CRC") to one with a payload. Section 3.3 shows which requests are affected. The FDT's parser, the bootloader and the reference phone client's decoder each find the next message in a different way (section 3.12).

Firmware-update frames avoid the hazard with base64 payloads and extra `.` bytes, called salt bytes. Other frames have no salt.

This chapter does not list the commands or describe the stream timing. They are in [Host commands](04-host-commands.md) and [Measurement stream](05-measurement-stream.md). The firmware-update sequence is not part of this edition.

## 3.1 Frame layouts

All multi-byte fields are little-endian (low byte first). The CRC is always the two bytes before `04 04`, and it covers bytes 2 to n-5 of the frame.

In the layouts below, `pa` is the platform address, `da` is the destination byte (the pad address), `cmd` is the command code, and `crc_lo crc_hi` are the two CRC bytes. An ACK reply confirms a command (byte 4 is 0x06). A NACK reply refuses it (byte 4 is 0x15) and carries an error code in `err_lo err_hi`.

| Frame | Length | Byte layout | Evidence |
|---|---|---|---|
| Request | 9 + payload | `FE ED pa da cmd [payload] crc_lo crc_hi 04 04` | vector |
| ACK reply | 9 | `BE EF pa cmd 06 crc_lo crc_hi 04 04` | vector |
| NACK reply | 11 | `BE EF pa cmd 15 err_lo err_hi crc_lo crc_hi 04 04` | code |
| Stream frame (also the START reply) | 24 | `BE EF pa 01 ts[4] fx fy fz mx my mz crc_lo crc_hi 04 04` | vector |
| GET_CURRENT_CONFIG reply | 24 | `BE EF 00 1A t1 ... t16 crc_lo crc_hi 04 04` | code |
| GET_STATUS record (one per platform, plus one general) | 86 | `BE EF pa 22 errorFlags[4] temp serial[20] ssid[30] ip[4] mask[4] gw[4] cache[4] calX calY calZ soc crc_lo crc_hi 04 04` | vector |
| Firmware-update reply | 18 | `BE EF 00 40 subop status value1[4] value2[4] crc_lo crc_hi 04 04` | code |

In the stream frame, `fx fy fz mx my mz` are six 2-byte values: three forces and three moments (section 3.7). The other reply sizes are in section 3.6. The sizes in this table and in section 3.6 are the sizes of the firmware's packed structures, recomputed in Python from the field lists.

## 3.2 The CRC

Evidence: code and vector.

The CRC (cyclic redundancy check) is a 16-bit checksum that detects damaged frames. This protocol uses CRC-16/CCITT-FALSE:

| Parameter | Value |
|---|---|
| Initial value | 0xFFFF |
| Polynomial | 0x1021 |
| Reflection | none |
| Final XOR | none |
| Check value over the ASCII string `123456789` | 0x29B1, the standard value for this variant |

The CRC is stored low byte first. Replies compute it the same way as requests, over the bytes from the platform address up to the CRC field.

The reference phone client has its own copy of the CRC routine, and the bootloader has another. Both use the same parameters.

## 3.3 The end marker and the 0x04 hazard

Evidence: code. The scan of affected requests below is arithmetic over the CRC definition and has not been run against an FDT.

Every frame ends in `04 04`, and nothing is escaped. The receive splitter, the part of the FDT that cuts the incoming bytes into messages, closes a message on the first pair of `04` bytes it sees, wherever that pair is. This holds even inside the payload or the CRC.

A CRC high byte of 0x04 therefore closes the message one byte early: that byte and the first byte of the end marker form a pair. The last `04` then starts the next message. A CRC low byte of 0x04 does no harm on its own, because the pair is not complete unless the high byte is also 04.

### What goes wrong

Three cases follow from the code.

- **A request without a payload.** `FE ED FF 01 21 8D 04 04 04` is a request to platform FF, pad 01, command 0x21 (RUN_SELF_TEST), with CRC 0x048D. The splitter hands over the 8 bytes `FE ED FF 01 21 8D 04 04`. The parser returns at once because it needs at least 9 bytes. The request is dropped without a NACK, and the leftover `04` is held as the start of the next message.
- **A request with a payload.** `FE ED 00 00 12 2C 3F 04 04 04` is SET_CHANNEL_MASK with payload 0x2C and CRC 0x043F. The splitter hands over a 9-byte message. The parser reads its CRC from the payload byte and the CRC low byte, so the check fails. The FDT answers `BE EF 00 12 15 09 00 C8 F5 04 04`, which is NACK 9. The request was valid.
- **Replies.** A reader that splits replies on `04 04` cuts a reply whose CRC high byte is 0x04. A decoder that reads each reply by its header and length is not affected (section 3.12).

### Which requests are affected

The hazard is not rare. Take the 47 documented command codes, the platform addresses 00, 01, 02 and FF, and the `da` values 00 to 04 and FF. Five requests without a payload then have a CRC high byte of 0x04:

| `pa` | `da` | Command code |
|---|---|---|
| 00 | 04 | 0x22 |
| 02 | 04 | 0x53 |
| FF | 01 | 0x21 |
| FF | 03 | 0x14 |
| FF | FF | 0x22 |

Any other address pair has about the same one-in-256 chance per command code. Command code 0x63, new in firmware 1.2.7.0, adds no such request.

### The minimal client's frames are safe

The five frames of a minimal client have no 04 byte in their CRC:

| Frame | CRC |
|---|---|
| KEEP_ALIVE with 600 s | 0x823E |
| START | 0x1021 |
| STOP (to platform FF) | 0x535A |
| GET_STATUS | 0xC8BC |
| SET_TARE to the broadcast platform (all plates), no payload: `FE ED FF 00 1B A5 A0 04 04` | 0xA0A5 |

The BLE bridge sends the same STOP frame when a session ends.

## 3.4 What the FDT does with a message

Evidence: code.

1. The receive path keeps bytes until it sees `04 04`. Each serial port (UART) has its own splitter and DMA cursor (read position in the receive buffer). A message longer than the 320-byte message buffer sets an overflow flag and is not delivered.
2. A delivered message is put in the command queue together with its port. The queue has 16 slots, of which 15 can hold a command, because one slot must stay empty to tell a full queue from an empty one. A command that finds the queue full is dropped and counted. A burst larger than 15 commands therefore loses commands.
3. The main loop takes the oldest message, records its port as the active port (the port that replies go to), and parses it.
4. The parser does the following, in order.
   - If the message is at least 9 bytes long and does not start with `FE ED`, the parser searches from byte 1 for the first `FE ED` and drops the bytes before it. This is the FDT's only way to resynchronise.
   - A message shorter than 9 bytes, or one without a header, gets no reply.
   - A CRC that does not match gets NACK 9.
   - End bytes that are not `04 04` get NACK 7. The splitter only closes messages on `04 04`, so the splitter never leads to this branch. That comes from reading the code and has not been run.
   - A payload that is shorter than the command needs, or an index out of range, gets NACK 3. The minimum payloads are:

     | Command | Minimum payload |
     |---|---|
     | SET_FILTER | 3 bytes |
     | SET_SAMPLING_RATE, KEEP_ALIVE and PADS_SAVE_FACTORY_GF | 2 bytes |
     | SET_CHANNEL_MASK, INCREASE_VALUE, DECREASE_VALUE, ANALOG_ENABLE and SET_SERIAL_PARAM | 1 byte |

     The debug commands 0x60 to 0x63 are not in this list. Each checks its own payload and answers NACK 3.
   - For a valid command, the parser stores its addresses and its length, and its port becomes the active port.
5. Execution first refuses, with NACK 8, a command that would disturb the pads while their firmware is being updated. It then runs the handler for the command code. Every accepted command resets the sleep counter (section 3.9).

A command code that the FDT does not handle gets NACK 7. In firmware 1.2.8.0 these are 0x02, 0x03, 0x04, 0x17, 0x32, 0x50, 0x51, 0x54 and 0x55.

## 3.5 Error codes

Evidence: code.

A NACK reply carries its error code as two little-endian bytes.

| Code | Name | Sent when (examples from the code) |
|---|---|---|
| 1 | ERR_PLATFORM_NOT_EXIST | SET_TARE (zero a plate) names a platform with no plate |
| 2 | ERR_PLATFORM_NO_RESPONSE | SET_TARE finds no response from the plates |
| 3 | ERR_INVALID_PARAMETER | A payload or index fails the parser checks; SET_SERIAL_PARAM outside 1 to 6; SET_FILTER refused; DEBUG_ADC_CLOCK_DRIVE or DEBUG_POLL_TIMING out of range; the pad-sample debug command 0x63 without its byte or with a value above 1 |
| 7 | ERR_UNKNOWN_COMMAND | A command code that the FDT does not handle |
| 8 | ERR_UNEFFECTIVE_COMMAND | The command cannot take effect now: a pad-disturbing command during a pad update; START or SET_CALIBRATION during a firmware update; SET_TARE during a firmware update; from 1.2.8.6, SET_TARE while streaming when the newest 20 ms of a pad are not steady or too few readings are held |
| 9 | ERR_CRC | A request CRC does not match |

## 3.6 Reply kinds and reply rules

Evidence: code.

Each command gets one of the following kinds of reply.

| Kind | Frame | Commands |
|---|---|---|
| ACK | 9 bytes, ack 0x06 | STOP_STREAM 0x05 and END_CALIBRATION 0x16; SET_SAMPLING_RATE 0x07; SET_CHANNEL_MASK 0x12; RUN_SELF_TEST 0x21 (sends the ACK and runs no test); CONTROLLER_RESET 0x25; SET_FILTER 0x1C; SET_TARE 0x1B; ANALOG_TEST 0x39; SAVE_CALIBRATION 0x19; SET_SERIAL_PARAM 0x31; SERVER_AP_ENABLE 0x33; ANALOG_ENABLE 0x34; SERVER_BT_ENABLE 0x35; SERVER_USB_ENABLE 0x36; PADS_SAVE_FACTORY_GF 0x53; DEBUG_ADC_CLOCK_DRIVE 0x60; DEBUG_POLL_TIMING 0x61; DEBUG_PADS_RESTART 0x62; the pad-sample debug command 0x63 |
| Data | see the table below | GET_CURRENT_CONFIG 0x1A; GET_SAMPLING_RATE 0x08; GET_CHANNEL_MASK 0x13; GET_STATUS 0x22; GET_SERIAL_NUMBER 0x24; GET_FW_VERSION 0x23; GET_PAD_HEALTH 0x27; SET_LAYOUT 0x18 |
| Stream-type | 24 bytes, cmd 0x01 | START 0x01, and SET_CALIBRATION 0x11, which runs the same code |
| NACK | 11 bytes | Any error in section 3.5 |
| None | nothing from the FDT | KEEP_ALIVE 0x26; GET_FRAME 0x06; INCREASE_VALUE 0x14 and DECREASE_VALUE 0x15 (no reply to a request that passes the checks in section 3.4; the FDT writes a debug line to its USART2 debug port, not a frame); PRINTOUT_ENABLE 0x37 and PRINTOUT_DISABLE 0x38 |
| Firmware update | 18 bytes | FIRMWARE_UPDATE 0x40 (do not send; section 3.11) |
| Factory gain | 16 bytes, no command byte | PADS_GET_FACTORY_GF 0x52 |

Sizes of the data replies, from the packed structures:

| Reply | Bytes |
|---|---|
| GET_CURRENT_CONFIG 0x1A | 24 bytes |
| GET_SAMPLING_RATE 0x08 | 10 bytes |
| GET_CHANNEL_MASK 0x13 | 9 bytes |
| GET_STATUS 0x22 | 86 bytes per record |
| GET_SERIAL_NUMBER 0x24 | 28 bytes |
| GET_FW_VERSION 0x23 | 38 bytes |
| GET_PAD_HEALTH 0x27 | 120 bytes |
| SET_LAYOUT 0x18 | 32 bytes |

### Rules a client can rely on

**Headers and addresses**

- Every reply starts with `BE EF`.
- Most replies echo the request's platform address. The configuration reply and the firmware-update reply use address 0. Each GET_STATUS record carries its own address: 0 for the general record, and 1 or 2 for a plate.
- Most replies echo the command code. The factory-gain reply does not: its fourth byte is the pad address.
- A NACK replaces the normal reply for that command.
- A reply goes to the port of the last accepted command, and waits up to 50 ms for room in the transmit buffer (sections 2.3 and 2.8 of [Transports](02-transports.md)).

**START and SET_CALIBRATION**

- They send no ACK. Each sends one stream-type frame for platform slot 1 and one for slot 2, with timestamp 0, and then enables the stream. The `pa` byte of each frame is the plate's stored address. It is 0 until that plate has answered its configuration, so the two frames need not carry addresses 1 and 2.
- Both commands first look for the plates again (platform redetection). If fewer than two plates are known, the FDT searches for them. Within 8 s of start-up, it waits for a plate that has not answered yet. It then tares (sets to zero) each detected plate that has had no tare attempt since boot.

**Waiting for replies**

- A configuration query (0x1A) also waits for a missing plate within 8 s of start-up before it replies. A client that sends 0x1A or START soon after the FDT starts must allow for that wait in its reply timeout ([Host commands](04-host-commands.md), section 3.8).
- KEEP_ALIVE sends no reply. A host cannot tell from a reply that the FDT received it.
- A GET_STATUS answer is several records with no marker after the last one, so the client decides when the answer is complete. From SDK 0.3.4 the Python and TypeScript clients stop at the first of these:
  - five records (the most a reply holds);
  - a quiet gap with no further status record (other replies that arrive meanwhile do not extend it);
  - an overall time limit for the whole read (Python counts it from the first record, TypeScript from the request).

  A host that writes its own client should limit the wait the same way, so that a stream of unrelated replies cannot keep it collecting.

## 3.7 The stream frame

The stream frame is the 24-byte reply in section 3.1. Its fields are these.

- `pa` is the plate's platform number. It is 0 until the plate has answered its configuration (code).
- `cmd` is 0x01.
- `ts` is the frame time, also called the stamp: an unsigned 32-bit count of ticks. A tick is 0.1 ms. The FDT's timer TIM2 ticks every SystemCoreClock / 10,000 cycles, that is at 10 kHz. The count restarts at 0 with each stream (code).
- The six channels are signed 16-bit values in the order forceX, forceY, forceZ, momentX, momentY, momentZ. The values are scaled by the platform factors and a constant of 98/100000, then converted to int16 with a plain cast and no saturation (a value outside the int16 range is not limited to it). From firmware 1.2.8.24, the value is clipped at the int16 limit instead ([Measurement stream](05-measurement-stream.md), section 13).

The frame has no quality, gap or health field. The health bits are in the `errorFlags` of GET_STATUS and in GET_PAD_HEALTH ([Status, health and versions](06-status-health-versions.md)).

### What the stamp means

[Measurement stream](05-measurement-stream.md) gives the full stamp rules. In short, this applies to every build except the synthetic test image (a firmware build for transport tests):

- Once a pad of a plate delivers queued samples (buffered readings) in a stream, that plate's frames are stamped with their own time on the frame grid until the stream stops. The frame grid is a fixed schedule of frame times.
- Any other frame is stamped with the mean time at which its pad replies were polled, as before firmware 1.2.8.

Neither stamp is the time at which the frame was sent. Each platform's stamps always increase.

### When frames are sent

Outside the synthetic test image:

- The frames of each plate lie on one grid at the filter's design rate per plate (the rate set for the low-pass filter). It defaults to 500 per second in 1.2.8.0 (1,000 from 1.2.8.8).
- Frame m is for TIM2 tick m x 10,000 / rate, rounded.
- A frame is sent a fixed delay (the latency) after its time, so that its pad data has arrived. The latency is zero while the debug command 0x63 has queued samples switched off.
- The FDT's main loop sends at most one frame per pass. After a stall, it skips the older frames that are due, so at most two frames go out back to back.

A plate with no new pad data for a frame is counted in `stale_frames`, and its frame is still sent with the held (previous) values. A code comment records about 626 frames per second per plate for the free-running rate that this fixed schedule replaced. A lab record gives 500.1 frames per second per plate on firmware 1.2.3.3 (measured, not the 1.2.8.0 build). The 1.2.8.0 build has not been run on hardware. The same stamp grid has run on real FDTs with firmware 1.2.8.24 (measured, [Measurement stream](05-measurement-stream.md)). [Measurement stream](05-measurement-stream.md) covers stream rate and timing.

### Example

This example comes from the transport test. It is a START frame for platform 1 with forceX -123, forceZ 456 and timestamp 123456, and the other channels at zero. It is 24 bytes with a valid CRC:

`BE EF 01 01 40 E2 01 00 85 FF 00 00 C8 01 00 00 00 00 00 00 06 4C 04 04`

The CRC over bytes 2 to 19 is 0x4C06, which matches the bytes `06 4C` (worked example, recomputed in Python).

## 3.8 Worked examples

Evidence: vector for examples A and B (KEEP_ALIVE, STOP), otherwise recomputed in Python. Each CRC matches the bytes on the wire.

### Example A: KEEP_ALIVE with 600 seconds

The request is 11 bytes:

`FE ED 00 00 26 58 02 3E 82 04 04`

The CRC covers `00 00 26 58 02` and is 0x823E. The payload `58 02` is 600 as a little-endian 16-bit value. The FDT sets the sleep interval to 600 s and clears the sleep counter, and it sends no reply. The request needs at least 11 bytes. A phone client that is known to work sends this frame every 30 s (section 3.10).

### Example B: STOP and its ACK

The request is for platform 0 and pad 0:

`FE ED 00 00 05 39 9C 04 04`

Its CRC covers `00 00 05` and is 0x9C39. The reply is:

`BE EF 00 05 06 AF 53 04 04`

The reply's CRC covers `00 05 06` and is 0x53AF. The FDT sends the ACK first and then disables the stream. A phone client and the bridge send the same command to the broadcast platform address, as `FE ED FF 00 05 5A 53 04 04` with CRC 0x535A. Its ACK echoes address FF.

### Example C: the zero-payload hazard

This example is in section 3.3. Its bytes are `FE ED FF 01 21 8D 04 04 04`, and the FDT drops it silently.

## 3.9 KEEP_ALIVE is a sleep timer, not a watchdog

Evidence: code. This section describes firmware 1.2.8.0. Earlier builds may differ.

KEEP_ALIVE sets how long the FDT waits without hearing from a host before it goes to sleep. It does not restart or reset anything when a host disappears.

- The value is the sleep interval in seconds. The default is 600 s. An interval of 0 turns sleep off.
- The timer counts 10,000 ticks per second. The FDT sleeps when no host has been heard for longer than the interval.
- In 1.2.8.0, any accepted command counts as hearing from a host.
- The FDT never sleeps while it streams.

When the timer expires, the FDT switches the pads off, stops USART1 (its link to the pads) and TIM2, and enters sleep. On wake it switches the pads on and marks them for a cold boot (a start from power-on). Nothing resets the FDT when a host goes quiet. The sleep only powers the pads down.

## 3.10 A known-good client cadence

Evidence: code (a phone client that is known to work).

This is the timing that the reference phone client uses:

1. Before START, it writes the KEEP_ALIVE frame first, then waits a short interval before it writes START.
2. While samples arrive, it writes the KEEP_ALIVE frame every 30 s and a GET_STATUS request every 10 s. The first status query comes 3 s after the stream starts.
3. It writes a broadcast SET_TARE (0x1B) only when the operator asks for it while the stream is live and nothing is being recorded. It takes a 9-byte ACK as success, and it queries the status again as soon as the reply arrives. The FDT runs the tare inside the command, so the stream pauses while the tare runs.

Whether a connected phone that sends nothing keeps the FDT awake is not covered by these code paths (not yet measured).

## 3.11 Firmware-update frames

Evidence: code.

Do not send firmware-update frames from a general host client. This section describes only their framing.

Firmware-update requests use command 0x40 and carry the sub-operation in the destination byte. The layout is:

`FE ED 00 <subop> 40 <base64 payload> <'.' x k> <crc16 LE> 04 04`

The base64 alphabet contains no 04, so the payload cannot close the frame early. To protect the CRC too, the host appends k salt bytes `.` (0x2E) until neither CRC byte is 0x04. The decoder strips trailing `.` and `=` before it decodes.

Other requests have no salt. Their payload bytes are passed on as they arrive. A client must not add `.` bytes to them.

The firmware-update reply is 18 bytes: `BE EF 00 40 <subop> <status> <value1 u32 LE> <value2 u32 LE> <crc16 LE> 04 04`. The CRC covers bytes 2 to 13. The bootloader builds the same reply.

## 3.12 Resynchronisation: three parsers compared

Evidence: code.

Resynchronisation means locating the start of the next good message after unexpected bytes. The FDT's firmware, its bootloader (the small program that installs firmware) and the reference phone client do it differently:

| Parser | Starts a message at | Ends a message at | Bytes before a header |
|---|---|---|---|
| FDT firmware, USB and BLE | Any `FE ED` found in the buffer | A `04 04` pair | Searched for and dropped |
| Bootloader, UART4 and USART3 | The first byte after the previous `04 04` | A `04 04` pair | The message is dropped without a reply |
| Reference phone client decoder, replies only | A `BE EF` found anywhere | The known length for the command; 9 or 11 bytes for an ACK or NACK; for a command with no known length, the first length from 8 to 320 that passes the `04 04` and CRC check | Dropped up to the header. A known-length candidate that fails its check loses one byte |

### The FDT and the bootloader

The FDT searches for `FE ED` because junk before a header used to make the next command vanish silently.

The bootloader has no such search. It answers only GET_FW_VERSION (0x23) and FIRMWARE_UPDATE (0x40), and it returns no reply to any other command. A client that talks to the bootloader must send one of these two.

### The reference phone client's decoder

The decoder knows the reply lengths for a short list of commands:

| Reply | Length | Command code |
|---|---|---|
| stream | 24 | 0x01 |
| GET_SAMPLING_RATE | 10 | 0x08 |
| GET_CHANNEL_MASK | 9 | 0x13 |
| SET_LAYOUT | 32 | 0x18 |
| GET_CURRENT_CONFIG | 24 | 0x1A |
| GET_STATUS | 86 | 0x22 |
| GET_FW_VERSION | 38 | 0x23 |
| GET_SERIAL_NUMBER | 28 | 0x24 |

It handles other cases like this:

- STOP (0x05) has no entry, so its reply is taken by the ACK rule.
- A 9-byte ACK (byte 4 is 0x06) or an 11-byte NACK (byte 4 is 0x15) is accepted for any command other than the stream, when it passes the check.
- A reply to a command with no known length, such as a firmware-update reply or GET_PAD_HEALTH, is taken at the first length from 8 to 320 that passes the check.
- A known-length candidate that fails its check loses one byte.
- A GET_STATUS of 85 bytes is accepted when the 86-byte candidate is not taken and the 85-byte check passes. The 85-byte form is for older firmware and is not a second format ([Status, health and versions](06-status-health-versions.md), section 6).

### What your client should check

Check each reply in this order:

1. The `BE EF` header.
2. The echoed platform address and command code.
3. The `04 04` end marker.
4. The CRC over bytes 2 to n-5.

A NACK 9 to a request does not always mean that the line damaged the request. If the request's CRC high byte is 0x04, the FDT sends this NACK for a frame that was built correctly (section 3.3). Compute the CRC before you send, and treat a frame whose CRC high byte is 0x04 as one that cannot be sent as built.
