# 06. Status, health and versions

Read the FDT's status, pad health, firmware version and serial number: byte layouts, error bits, battery level and reply lengths.

Public edition of the SDK specification. Statements are marked code (read in the firmware), measured (seen on a device) or vector (covered by the test vectors).

This chapter specifies the four read-only replies that describe the FDT (Force Data Terminal) at firmware 1.2.8.0. The **host** is the computer or phone that talks to the FDT.

| Request | Code | What the reply tells you | SDK clients | Layout |
|---|---|---|---|---|
| GET_STATUS | 0x22 | Error bits, calibration factors, battery level and serial port settings | Send it | Sections 2 to 6 |
| GET_PAD_HEALTH | 0x27 | Counters and flags for each pad | Not exposed | Sections 7 and 8 |
| GET_FW_VERSION | 0x23 | Firmware version | Send it | Section 9 |
| GET_SERIAL_NUMBER | 0x24 | Serial ID of the FDT | Not exposed | Section 10 |

For each reply, the chapter gives the byte layout that the code builds, the meaning of its bits and fields, and the length rule for the 85-, 86- and 88-byte status variants. Section 6 records what each known decoder does with each length, and Section 6.5 gives the rule that the SDK applies.

This chapter does not define the request and reply envelope or the CRC (checksum); read [Host link framing: request, reply and stream frames](03-host-link-framing.md). It does not cover how the FDT dispatches and guards commands ([Host commands](04-host-commands.md)) or the 24-byte stream frame ([Measurement stream](05-measurement-stream.md)).

Words used in this chapter:

- **Plate**: one force plate. Firmware names call it a **platform**.
- **Pad**: a sensor unit inside a plate. A single plate has one pad and a double plate has two.
- **Record**: one block of a GET_STATUS reply. The reply has one record for the FDT itself (the **general record**, address 0) and one for each detected plate.
- **Tare**: the zero offset of a pad. To tare is to take a new zero.

## Read status and version: the short version

To read the status:

1. Send GET_STATUS: `FE ED 00 00 22 BC C8 04 04` (vector).
2. Receive one record for address 0, then one for each detected plate. Current firmware sends 86 bytes per record; older firmware sends 85.
3. For each record, check the header `BE EF`, the command 0x22, the end marker `04 04` and the CRC. In an 86-byte record, the CRC in bytes 82-83 covers bytes 2 to 81.
4. Read the address (byte 2) and errorFlags (bytes 4 to 7, little-endian; Section 4). Read the battery level from byte 81 of the general record (255 means not measured).

To read the firmware version, send GET_FW_VERSION: `FE ED 00 00 23 9D D8 04 04` (vector). The reply is 38 bytes, and the version text starts at byte 4 (Section 9).

With the Python client, the same reads are:

```python
status = await fdt.get_status()
print(status.general.batterySOC)    # 255 = not measured; None on an 85-byte record
for record in status.platforms:
    print(record.platform_address, hex(record.errorFlags))
version = await fdt.get_firmware_version()
print(version.stm32FW)
```

The TypeScript client has `getStatus()` and `getFirmwareVersion()`.

### Example: decode one status record

This is the plate 1 record of Table 3.2. It was computed from the layout, not captured from a device.

| Bytes | Hex on the wire | Meaning |
|---|---|---|
| 0-1 | `be ef` | Header |
| 2 | `01` | Plate 1 |
| 3 | `22` | GET_STATUS |
| 4-7 | `00 00 00 00` | errorFlags: no bit set |
| 8 | `00` | Temperature field, always 0 |
| 9-28 | starts `31 35 30 30 30 30 30` | Serial settings, the text `1500000,8,n,1` |
| 29-74 | all `00` | Unused fields |
| 75-76 | `23 00` | Calibration factor X: 35 |
| 77-78 | `00 00` | Calibration factor Y: 0 in this example |
| 79-80 | `2b 00` | Calibration factor Z: 43 |
| 81 | `ff` | Battery: 255, not measured |
| 82-83 | `f4 cc` | CRC 0xCCF4 over bytes 2 to 81 |
| 84-85 | `04 04` | End marker |

An errorFlags value of 0x00001001 in a plate record (bytes `01 10 00 00`) has bit 0 and bit 12 set: pad 1 is not answering, and pad 1 has restarted and needs a tare (Table 4.1).

## 1. Scope and reading rules

Byte numbers count from zero, in the order the FDT sends the bytes. The structs are packed (they have no padding bytes), so every offset in this chapter is a wire offset.

The byte layouts are the C structs of the firmware. All four requests are read-only, as [Host commands](04-host-commands.md), Section 1, defines it: each reply is built from RAM, and no request starts traffic on the pad bus (Table 2.1).

The code described here builds FDT application 1.2.8.0, FDT bootloader 1.0.0.3 and pad application 2.8.0.0, whose channel-7 version value is 11 (Section 8). The four reply layouts are the same as in 1.2.6.5. Two things changed since then:

- how the pad records behind errorFlags and GET_PAD_HEALTH are filled while a pad answers with **queued samples**, that is, with every conversion (converter reading) since its previous answer (Sections 7.6 and 8.4);
- the version texts (Section 9).

The status record runs on real FDTs: firmware 1.2.8.24 answered GET_STATUS with three 86-byte records (the general record and two plates), each decoded with a valid CRC, and GET_FW_VERSION with its 38-byte reply (measured with the SDK's Python client, 2 November 2026). The pad records of Sections 7 and 8 come from the code and from host tests that simulate the pads (not yet measured on a device).

## 2. Requests and record order

**Table 2.1 The four requests**

| Request | Code | Payload | Reply bytes | Pad bus traffic | Evidence |
|---|---|---|---|---|---|
| GET_STATUS | 0x22 | None. The request `pa` (platform address) does not select records. Send 0; from firmware 1.2.8.7 and 1.2.8.8, 0xFF selects 88-byte records (Section 5) | k records of one length, k = 1 + N (Table 2.2): 86 bytes per record in the 86-byte form, 85 in the legacy form (Section 6.1) | None | vector |
| GET_FW_VERSION | 0x23 | None | 38 | None | vector |
| GET_SERIAL_NUMBER | 0x24 | None | 28 | None | code |
| GET_PAD_HEALTH | 0x27 | None | 120 | None | code |

A pad firmware update job does not refuse these four codes: none of them is in the pad-disturbing list ([Host commands](04-host-commands.md), Table 2.1). Only the generic checks of that table apply. Each reply builder reads RAM, and the serial builder also reads the fixed address of the microcontroller's unique ID.

**Which records are sent.** The GET_STATUS builder ignores the request's `pa` when it chooses records. It sends the record for address 0 first, then one record for each of addresses 1 and 2 whose `platform_type` is not PLATFORM_NONE. PLATFORM_NONE is 0, PLATFORM_SINGLE is 1 and PLATFORM_DOUBLE is 2. No record is sent for an address above 2 on a two-plate firmware; four-plate firmware is described in Section 2.1.

Each record is a separate write. A record that finds the transmit buffer (the TX ring) full is dropped on its own, as [Host commands](04-host-commands.md), Section 2, describes. Find each record by its own header and CRC, and do not rely on the record count.

**Reply length.** A GET_STATUS reply is k records, with k = 1 + N, where N is the number of addresses 1 and 2 whose type is not PLATFORM_NONE. So k is 1, 2 or 3, and all records of one reply have the same length.

- The 86-byte form (current firmware) has 86 bytes per record, so the reply is 86 x k bytes.
- The legacy form has 85 bytes per record, so its reply is 85 x k bytes. The legacy k = 1 case has a capture and two vectors. The legacy k = 2 and k = 3 cases are not yet measured.

For k from 1 to 3 the two forms never give the same total: 85, 170 and 255 against 86, 172 and 258. The total length therefore gives both the form and k.

**Table 2.2 GET_STATUS reply length by the number of detected plates**

| Detected plates N | Records k = 1 + N | 86-byte form, 86 x k | Legacy form, 85 x k |
|---|---|---|---|
| 0 | 1: address 0 | 86 | 85, one capture and two vectors |
| 1 | 2: address 0, then the one detected address | 172 | 170, not yet measured |
| 2 | 3: addresses 0, 1 and 2 | 258 | 255, not yet measured |

The firmware's own transport test covers N = 1 only. No test covers N = 2 for firmware. A phone-client test log summarises one device reply of 258 bytes as three 86-byte records, each with a valid CRC, and gives no bytes. The log labels the device `1.1-UART4-b3`. No capture holds the bytes of a multi-record reply. The vectors hold a derived three-record reply of 258 bytes.

**Which plates appear.** GET_STATUS reports the plates that are detected when the request arrives. A plate becomes detected when one of its pads sends a config reply, a frame reply or a GET_SAMPLES answer. The GET_STATUS handler only builds the reply, so it neither probes the pad bus nor waits for a plate.

Only a config query (0x1A), START and SET_CALIBRATION (0x11, which shares the START handler) wait for a plate that has not answered yet, and only while the uptime is below 8 s. Outside a stream the FDT probes an undetected plate once a second.

A status reply sent soon after a restart can therefore hold fewer records than there are plates, and a later reply can hold more. [Host commands](04-host-commands.md), Section 3.8, describes the wait in 0x1A and START.

### 2.1 Four platforms

Firmware with four plates ([Measurement stream](05-measurement-stream.md), Section 14) differs as follows:

- It has PLATFORMS_MAX 4 + 1, and the GET_STATUS builder loops over addresses 1 to 4. So N is 0 to 4 and k is 1 to 5.
- A four-plate FDT answers with 430 bytes in the 86-byte form (86 x 5).
- The totals of the two forms still never collide: 340 and 425 against 344 and 430 for k = 4 and 5.
- A platform that is not detected has no record, so plates 1, 2 and 4 give k = 4 with addresses 0, 1, 2, 4.
- GET_PAD_HEALTH (0x27) keeps its 120-byte layout for platforms 1 and 2. It answers a request addressed to platform 3 or 4 with platforms 3 and 4 in the same layout.
- GET_CURRENT_CONFIG keeps its 16 type bytes, byte 0 for platform 1.

The Python and TypeScript clients accept up to five records from SDK 0.3.1.

## 3. The status record (86 bytes)

**Table 3.1 GET_STATUS record in firmware 1.2.8.0**

| Bytes | Size | Field | Type and wire order | Content in 1.2.8.0 | Evidence |
|---|---|---|---|---|---|
| 0-1 | 2 | header | uint16, `BE EF` on the wire | Reply marker 0xEFBE | vector |
| 2 | 1 | platform_address | uint8 | 0 for the general record, 1 or 2 for a plate | vector |
| 3 | 1 | commandCode | uint8 | 0x22 | vector |
| 4-7 | 4 | errorFlags | uint32, little-endian | Problem bits (Section 4) | code |
| 8 | 1 | temperature | int8 | Always 0. No code assigns it | code |
| 9-28 | 20 | serialParams | char[20] | Serial port settings as the text `baud,8,n,1`, NUL-terminated | vector |
| 29-58 | 30 | wifiSSID | char[30] | Always zero | code |
| 59-62 | 4 | wifiIP | uint8[4] | Always zero | code |
| 63-66 | 4 | wifiMask | uint8[4] | Always zero | code |
| 67-70 | 4 | wifiGW | uint8[4] | Always zero | code |
| 71-74 | 4 | cacheFrames | uint32, little-endian | Always zero | code |
| 75-76 | 2 | calibrationFactorX | uint16, little-endian | Factor X of the plate; zero in the general record | vector |
| 77-78 | 2 | calibrationFactorY | uint16, little-endian | Factor Y of the plate; zero in the general record | code |
| 79-80 | 2 | calibrationFactorZ | uint16, little-endian | Factor Z of the plate; zero in the general record | vector |
| 81 | 1 | batterySOC | uint8 | Battery level. 255 (not measured) in this firmware (Section 5) | vector |
| 82-83 | 2 | crc | uint16, little-endian | CRC over bytes 2 to 81 | vector |
| 84-85 | 2 | eot1, eot2 | `04 04` | End marker | vector |

The CRC is the CRC-16/CCITT-FALSE that [Host link framing: request, reply and stream frames](03-host-link-framing.md) defines.

The record is zeroed before its fields are set. Any field that the code never assigns is therefore zero on the wire.

**serialParams.** The text is `1500000,8,n,1` when the request arrived on UART4 (the Bluetooth side), because the code then reports the default rate. On the other ports it reports the host rate held in RAM. Command 0x31 sets that value, and a later flash write stores it, as [Host commands](04-host-commands.md), Table 3.3, describes.

**Calibration factors.** These are the values that scale each force and moment ([Measurement stream](05-measurement-stream.md), Section 3.1).

**Table 3.2 Two derived records** (computed from Table 3.1 and the CRC routine. No capture contains these bytes.)

| Record | Wire bytes (hex) | CRC, bytes 82-83 | Inputs |
|---|---|---|---|
| General record, serialParams as the UART4 path writes it | `beef00220000000000313530303030302c382c6e2c310000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000ff80530404` | 0x5380 | No plate, factors zero, battery 255 |
| Plate 1 record, factor X 35 and factor Z 43 | `beef01220000000000313530303030302c382c6e2c310000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000230000002b00fff4cc0404` | 0xccf4 | The factors are 35 and 43. The firmware's transport test asserts some of these bytes: the address, the command, byte 81, the serial text and, for plate 1, bytes 75 and 79. It does not assert the whole record |

## 4. errorFlags

errorFlags is a 32-bit field of problem bits. A plate record reports the problems of that plate's own pads. The general record reports only whether any pad has a problem.

Evidence: read in the firmware code.

Keep three rules in mind:

- NOT_ANSWERING is judged only while a stream runs. With no stream, the bit is never set, even for a pad that has never answered. So outside a stream, errorFlags of 0 does not show that the pads answer.
- A pad that is outside its plate's type (pad 2 of a single plate) has no flags at all.
- An older code comment describes only three of the five groups of bits. The code sets all five.

In a plate record, pads 1 and 2 are the only pads in the loop.

**Table 4.1 errorFlags bits in a plate record**

| Bit for pad 1 | Bit for pad 2 | Set when | Pad flag |
|---|---|---|---|
| 0 | 1 | Streaming, and the pad has no reply, or its last reply is more than 50 ms old | 0x01 NOT_ANSWERING |
| 4 | 5 | The last tare got fewer than 20 of its 40 replies | 0x02 TARE_FAILED |
| 8 | 9 | The latest tare did not fail, and the last successful tare had noise above 60 counts | 0x04 NOISY |
| 12 | 13 | The pad needs a tare after a restart and has not been tared since | 0x08 RESTARTED |
| 16 | 17 | Pad firmware 6 or later and bit 10 of its health word (Section 8) set, or a rate fault measured while the pad answers with queued samples (Section 8.4); and the pad answers | 0x20 CLOCK_FAULT |

Each group is four bits wide, but only the bits for pads 1 and 2 are ever set. No other bit is set in a plate record. The BOOTING flag (0x10) is not mapped into errorFlags, and neither is the PRESENT flag (0x80).

**Table 4.2 errorFlags in the general record (address 0)**

| Bit | Set when |
|---|---|
| 0 | Any present pad of any plate has NOT_ANSWERING, TARE_FAILED, NOISY, RESTARTED or CLOCK_FAULT. BOOTING is not part of that test |
| All others | Never set |

The general record has no plate or pad number. Bit 0 therefore has two meanings: in the general record it means "some pad has a problem", and in a plate record it means "pad 1 is not answering".

## 5. batterySOC

The battery byte, batterySOC (state of charge), is a percentage from 0 to 100, or 255 for "not measured".

Evidence: code and vector.

**How to read it.** Take the battery level only from the general record of an 86-byte status reply. Read 255 as "not measured" and any other value up to 100 as a percentage.

**Which FDTs send a value.** From firmware 1.2.8.7 and 1.2.8.8 (15 October 2026), an FDT whose board has a voltage divider on the battery sense input sends a measured value in this byte: 0 to 100, linear from 3.4 V (0) to 4.2 V (100). Every other FDT sends 255.

**In firmware 1.2.8.0** the byte is always 255:

- The only firmware assignment is its initialiser. The status builder reads it.
- A code comment says that the board revision has no battery sense input wired to the firmware.
- The struct comment gives the range 0 to 100 for a measured value. This firmware never produces such a value.

**The 88-byte form.** From firmware 1.2.8.7 and 1.2.8.8, a status request with address 0xFF, as Movetrics Studio sends it, is answered with 88-byte records with the battery byte at offset 83. A request with address 0, as the SDK clients send it, keeps the 86-byte records of Table 3.1.

## 6. Status length variants

A status record can be 86 bytes long (current), 85 bytes (older firmware) or 88 bytes. Send your request with address 0 and accept 85 or 86 bytes, as Section 6.5 describes.

### 6.1 The three layouts in the sources

**Table 6.1 Layouts of the status record**

| Layout | Record length | Battery byte | CRC and end marker | Fields that differ from layout A | Evidence |
|---|---|---|---|---|---|
| A, firmware 1.2.8.0 | 86 | Byte 81 | CRC 82-83, EOT 84-85 | None. This is Table 3.1 | vector |
| B, earlier reference firmware and a 2026-09-25 capture | 85 | None | CRC 81-82, EOT 83-84 | None. Bytes 0 to 80 have the same offsets as in A | vector |
| C, an 88-byte appendix described in protocol notes | 88 | Byte 83 | CRC 84-85, EOT 86-87 | SSID 29-60 (32 bytes); IP 61-64; mask 65-68; gateway 69-72; cacheFrames 73-76; factors 77-82 | code |

Firmware 1.2.8.0 does not produce layout C, and no capture that the SDK knows holds it. Later firmware sends it only for a request with address 0xFF (Section 5). The 1.2.8.0 struct is 86 bytes, the earlier reference struct is 85 bytes, and the phone client tables hold 86 and 85. Static analysis of one host application (Studio 0.24.0) says it expects 88 bytes.

### 6.2 What each decoder does

This table records how existing decoders react. To write your own, follow Section 6.5.

**Table 6.2 Decoder behaviour by status length**

| Decoder | 85-byte record | 86-byte record | 88-byte record |
|---|---|---|---|
| Earlier Python reference, stream parser | Accepted as soon as 85 bytes are buffered and the CRC at 81-82 is valid | Rejected. The 85-byte candidate fails, so the first byte is dropped as an invalid candidate. `status.json` in vectors/ records the reference parser as reject | Rejected in the same way |
| Earlier Python reference, frame decoder | Decoded as `status` | Not decoded. Any length other than 85 is `unknown` | Not decoded |
| Phone client, frame decoder | Decoded once 86 bytes are buffered and the 86-byte candidate is invalid. Until then the decoder waits | Decoded when its CRC and end marker are valid | Rejected. The 86-byte candidate fails the CRC, and one byte is dropped |
| Phone client, stream decoder | Held until 86 bytes are buffered or the stream ends, then decoded (Section 6.3) | Decoded when its CRC is valid | Rejected as an invalid candidate |
| Phone client, battery reader | Ignored | Read at byte 81, when byte 2 is 0 | Ignored |
| Phone client, pad health reader | errorFlags read at bytes 4 to 7, when byte 2 is 1 or 2 | Read in the same way | Ignored |
| One host application (static analysis) | Waits for three more bytes | Not expected | Expected |

A phone-client unit test builds both 86-byte and 85-byte records and checks that the stream decoder returns both replies between stream frames. That test was not run for this edition.

### 6.3 The hold on an 85-byte record in the phone client's decoders

The phone client's decoders do not accept an 85-byte record at once. They hold it: they wait until 86 bytes are buffered, or the stream ends, and then check the 85-byte candidate. In both decoders the hold ends with the next byte that arrives.

On a running stream the next byte starts the next stream frame, so the hold is short. On a link with no further data, an 85-byte record stays buffered until more bytes arrive or the session ends. The earlier Python reference parser has no such hold, because its expected length is 85.

### 6.4 The CRC position separates the layouts

The three layouts place the CRC at different offsets: 81-82 in B, 82-83 in A and 84-85 in C (Table 6.1). Each decoder above tests the candidate length whose end marker and CRC are in place.

The protocol notes warn of one limit. When two layouts share a header and command, and one of them has a CRC-valid prefix, the CRC does not select between them. The notes give a synthetic 88-byte example. No capture contains that case.

### 6.5 The rule the SDK applies

To accept a GET_STATUS reply as the SDK does:

1. Check the total length. It must be 85 x k or 86 x k bytes, with k = 1 to 3 (Table 2.2). Reject any other length. The total length gives the form and k.
2. Check each record on its own: header, command, end marker and CRC. The CRC is at bytes 81-82 in the 85-byte form and at bytes 82-83 in the 86-byte form.
3. Check the record order on the whole reply. The first record must be the general record (address 0), and any platform records must follow in increasing order, with addresses 1 and 2 only. The rule holds for a reply of one record too, so a lone platform record is refused. The FDT sends the records in this order.

For four-plate firmware, the limits are k = 1 to 5 and addresses 1 to 4 (Section 2.1). The Python and TypeScript clients accept that from SDK 0.3.1.

The earlier Python reference decoder rejects the 86-byte form (Table 6.2), and the phone client's decoders accept it.

The 85 x 1 form has a capture and two vectors. The 85 x 2 and 85 x 3 forms are accepted under this rule and are not yet measured.

## 7. GET_PAD_HEALTH (0x27)

GET_PAD_HEALTH returns one 120-byte record with counters and flags for each pad. The SDK clients do not expose it (Section 11).

### 7.1 Record layout

Evidence: read in the firmware code. No vector covers the 120-byte reply.

**Table 7.1 GET_PAD_HEALTH record, 120 bytes**

| Bytes | Size | Field | Content |
|---|---|---|---|
| 0-1 | 2 | header | `BE EF` |
| 2 | 1 | platform_address | Request `pa`, echoed |
| 3 | 1 | commandCode | 0x27 |
| 4-99 | 96 | pad[2][2] | Four 24-byte entries, Table 7.2. The index is `[plate - 1][pad - 1]` |
| 100-103 | 4 | stale_frames[0] | Plate 1: frames sent while no pad of the plate had new data for the frame (Section 7.6) |
| 104-107 | 4 | stale_frames[1] | Plate 2: the same count |
| 108-111 | 4 | rs485_skipped_bytes | Bytes that the FDT's pad-bus receive scan passed over without decoding a message |
| 112-113 | 2 | filter_cutoff_dhz | Filter cutoff in units of 0.1 Hz; 0 when the filter is off |
| 114-115 | 2 | filter_sps | Filter sample rate in samples per second |
| 116-117 | 2 | crc | CRC over bytes 2 to 115 |
| 118-119 | 2 | eot1, eot2 | `04 04` |

The size is fixed by a static assert in the firmware. The reply is written from a zeroed struct.

### 7.2 The four entries

Each entry describes one pad.

**Table 7.2 `T_PadHealth` entry, 24 bytes.** Entry bases are 4 for pad [0][0], 28 for [0][1], 52 for [1][0] and 76 for [1][1].

| Offset in entry | Size | Field | Content |
|---|---|---|---|
| 0-3 | 4 | polls | Polls sent to the pad: GET_FRAME polls, and GET_SAMPLES requests while the pad answers with queued samples (Section 7.6) |
| 4-7 | 4 | replies | CRC-valid replies from the pad: frames, configs and GET_SAMPLES answers |
| 8-9 | 2 | ms_since_reply | Milliseconds since the last reply, saturating at 0xFFFE. 0xFFFF when the pad has never replied |
| 10-11 | 2 | tare_samples | Replies that the last tare averaged. Written by a failed tare as well |
| 12-13 | 2 | tare_noise_counts | Worst force-channel standard deviation of the last successful tare. A failed tare leaves the earlier value |
| 14 | 1 | flags | Pad flags, Table 7.3 |
| 15-18 | 4 | changed | Frame replies whose eight channels differ from the previous reply. For a pad on queued samples, each answer adds the number of new conversions it carries (Section 7.6) |
| 19-20 | 2 | cold_boots | Cold boots counted for the pad. Section 7.4 lists the sources |
| 21-22 | 2 | soft_resets | Soft resets the FDT sent to the pad. Section 7.4 lists the sources |
| 23 | 1 | pad_fw | Pad firmware version field, Section 8 |

### 7.3 Pad flags

**Table 7.3 Pad flags (entry byte 14)**

| Value | Name | Set when |
|---|---|---|
| 0x01 | PAD_HEALTH_NOT_ANSWERING | Streaming, and the pad has no reply or its last reply is more than 50 ms old |
| 0x02 | PAD_HEALTH_TARE_FAILED | The last tare got fewer than 20 of its 40 replies |
| 0x04 | PAD_HEALTH_NOISY | The latest tare did not fail, and the last successful tare had noise above 60 counts |
| 0x08 | PAD_HEALTH_RESTARTED | The pad needs a tare. A cold boot, a lost link or a soft reset sets it, and a successful tare clears it |
| 0x10 | PAD_HEALTH_BOOTING | The pad is not in its running state, or a reset is pending |
| 0x20 | PAD_HEALTH_CLOCK_FAULT | Pad firmware 6 or later and bit 10 of channel 7 set, or a rate fault measured while the pad answers with queued samples (Section 8.4); and the pad answers |
| 0x80 | PAD_HEALTH_PRESENT | The plate type includes this pad number |

The flags of a pad outside its plate's type are 0.

The firmware header file describes 0x20 as an ADC (analog-to-digital converter) clock fault for pad v2.3 and later. For pad v2.7, bit 10 also means held bursts in the last second. The FDT also sets the flag from its own check of the conversion period of a pad on queued samples (Section 8.4).

### 7.4 Where the counters are incremented

Evidence: read in the firmware code. None of this was observed on hardware.

`cold_boots` and `soft_resets` are the counters that a host most often needs to interpret, so their sources are listed here.

`cold_boots` goes up:

- when a pad replies with all-zero channels while it runs;
- when a pad answers again after the link was lost;
- at the wake from the keep-alive sleep;
- by a 0x62 power-off;
- when the pad firmware update code powers the pads on.

`soft_resets` goes up:

- by the start-up broadcast reset;
- by the recovery of a cold-booted pad;
- by a 0x25 that names a pad;
- by a 0x62 mode 1 broadcast;
- by a pad firmware update restart.

The header comment for `cold_boots` says the count covers restarts "the pad did on its own". The sources above include restarts that the FDT causes itself.

### 7.5 Tests

No test is known to call the GET_PAD_HEALTH builder. The only size check is the static assert.

### 7.6 Counters while a pad answers with queued samples

Evidence: code and simulation; not yet measured on a device.

While a stream runs, the FDT asks a pad for its queued conversions with GET_SAMPLES, instead of for a single frame with GET_FRAME, when all of these are true:

- the pad reports version 11 or higher;
- the pad is running;
- the pad has no reset pending;
- its `missed_in_row` count (the number of polls in a row without a reply) is below three.

The pad-sample debug command 0x63 switches this off and on in RAM ([Host commands](04-host-commands.md), Table 3.5). The fields of an entry then count as follows.

- **polls:** each GET_SAMPLES request counts as a poll, as each stream GET_FRAME poll does. The same function keeps `missed_in_row`. It counts a poll as missed only when the next poll of that pad is sent, so a pad that stops answering gets four GET_SAMPLES requests before the FDT asks it with GET_FRAME.
- **replies, ms_since_reply and NOT_ANSWERING:** a CRC-valid GET_SAMPLES answer for a valid pad address and plate type counts as a reply, also when it carries no new conversion.
- **changed:** each answer adds the number of conversions in it that the FDT had not received before. Conversions that the pad marked as repeated are included. The field then counts conversions, not replies with new readings. The count is expected to follow the nominal conversion rate of about 1,953 per second. This is not measured.
- **pad_fw and CLOCK_FAULT:** they come from the health word of the answer, which the pad fills with its channel-7 word (Section 8). The rate check can add CLOCK_FAULT (Section 8.4).
- **cold_boots:** the FDT does not look for all-zero readings in a GET_SAMPLES answer. A restarting pad stops answering GET_SAMPLES until its ADC runs. The GET_FRAME polls after a few misses find its all-zero readings, which count a cold boot as before. The lost-link check that counts a cold boot also runs for a GET_SAMPLES answer. A pad is asked with GET_SAMPLES only while its `missed_in_row` count is below three, and a lost link takes five, so the first answer after a lost link is a frame reply, and that reply counts the cold boot. This is read from the code and has not been observed.
- **stale_frames:** a frame counts as stale when no pad of its plate had new data for it. For a pad on GET_FRAME polling, that means no reply with readings since the previous frame. For a pad on queued samples, it means that the resampler (the step that computes readings at the frame's time) found no conversion near that time. A frame value made from some of the conversions, because others were missing, does not count as stale. The counters are only ever incremented.
- **rs485_skipped_bytes:** the receive scan decodes a GET_SAMPLES answer by its own header, 0xBEE5, so its bytes are not counted as skipped.

The queue and the resampler keep further counters for each pad: conversions received, lost and repeated, time-base restarts, and frame values made from all, some or none of the conversions they need. No reply in this chapter carries them.

Host tests check the poll count of a GET_SAMPLES request, the reply and changed counts, `pad_fw` 11 from the answer's health word, and the rate fault in `clock_fault`. No test builds a GET_PAD_HEALTH or GET_STATUS reply from these counters.

## 8. The pad health word and pad_fw

Each pad reports its firmware version and faults to the FDT in one 16-bit **health word**, carried in channel 7. A host never sees the raw word. It sees `pad_fw` and the CLOCK_FAULT flag.

### 8.1 What the pad puts in channel 7

Evidence: read in the firmware code.

The pad builds channel 7 as a 16-bit word with these fields:

- bits 15 to 12: the pad firmware version;
- bit 11: set when the ADC is not configured;
- bit 10: signal fault;
- bits 9 and 8: ADC re-initialisations, two bits;
- bits 7 to 0: dropped ADC frames, impulses and held bursts, as a wrapping count.

The version value of this firmware is 11. The pad application image header also carries the string "2.8.0.0". The 4-bit channel-7 value is a separate field. Pad application 2.8.0.0 raised it from 10 to 11. None of the replies in this chapter (0x22, 0x23 or 0x27) carries the string.

**Table 8.1 Version values named in the pad firmware header**

| Field value | Name in the header |
|---|---|
| 2 | v2 |
| 4 | v2.1 |
| 5 | v2.2 |
| 6 | v2.3 |
| 7 | v2.4 |
| 8 | v2.5 |
| 9 | v2.6 |
| 10 | v2.7 |
| 11 | v2.8 (GET_SAMPLES) |
| 3, 12 to 14 | Not named |

### 8.2 What the FDT keeps and the host sees

Evidence: read in the firmware code.

The FDT passes the health word of each reply to a health routine. For a frame reply the word is channel 7. For a GET_SAMPLES answer it is the answer's health field, which the pad fills with its channel-7 word.

The routine takes the version nibble (bits 15 to 12) and keeps it only when it is 2 to 14. Otherwise `pad_fw` is 0. It sets CLOCK_FAULT when `pad_fw` is 6 or higher and bit 10 is set.

The reason is in a code comment: older pad firmware has a sensor reading in channel 7, and a reading starting with 0xF is a small negative value, not a version. A value such as 0xFFFE gives the nibble 15, which the FDT rejects. The 1.2.6.5 firmware applied this rule to frame replies only.

The raw health word is not sent to the host. A host sees only `pad_fw` (byte 23 of each entry) and the CLOCK_FAULT flag.

### 8.3 Test words

Evidence: read in the code of a host test (simulated).

A host test checks these health words:

- 0x6400 gives `pad_fw` 6 with CLOCK_FAULT.
- 0x2000 gives `pad_fw` 2 without it.
- 0xA400 gives `pad_fw` 10 with it.
- 0xFFFE gives `pad_fw` 0 without it.
- A GET_SAMPLES answer with the health word 0xB005 gives `pad_fw` 11.

### 8.4 Version 11 and the rate check

Evidence: code and simulation; not yet measured on a device.

- `pad_fw` also selects how the pad is polled. A pad with `pad_fw` 11 or higher is asked for queued samples while it runs normally, so byte 23 of a GET_PAD_HEALTH entry tells a host which pads can use them (Section 7.6). A pad that leaves four requests in a row without an answer is asked with GET_FRAME again, because a miss is counted only when the next request is sent.
- While a pad answers with queued samples, the FDT measures the period of its conversions over windows of 1 s. From the third window on, it sets `rate_fault` when the measured period differs from the nominal one by more than 300 ppm (parts per million), and clears it otherwise. The nominal period is 2048 ADC clocks, 512 us at the default ADC clock of 4 MHz.
- Each answer sets `clock_fault` from its health word, and then also when `rate_fault` is set. The flag reaches errorFlags bits 16 and 17 and GET_PAD_HEALTH flag 0x20 in the usual way (Table 4.1, Table 7.3). A frame reply from the same pad sets it from the health word alone again. The header comments still describe the flag as a fault that the pad's ADC detects.
- Simulated pads from 2,000 ppm fast to 500 ppm slow set `rate_fault` exactly when the offset is above 300 ppm (simulated).

## 9. Version reply (GET_FW_VERSION, 0x23)

### 9.1 Firmware 1.2.8.0

**Table 9.1 GET_FW_VERSION reply, 38 bytes**

| Bytes | Field | Content | Evidence |
|---|---|---|---|
| 0-1 | header | `BE EF` | vector |
| 2 | platform_address | Request `pa`, echoed | vector |
| 3 | commandCode | 0x23 | vector |
| 4-18 | stm32FW | The FDT firmware version text "1.2.8.0", NUL-terminated | code |
| 19-33 | esp32FW | "000.000.000", a placeholder. The code says the FDT cannot see the version of the Bluetooth bridge | code |
| 34-35 | crc | CRC over bytes 2 to 33 | vector |
| 36-37 | eot1, eot2 | `04 04` | vector |

The release build sends "1.2.8.0", and the host test checks that text on the UART4 path. The synthetic build (a transport test build, [Measurement stream](05-measurement-stream.md), Section 4.9) sends "1.2.8.0-SYN". A real FDT on firmware 1.2.8.24 answered with `1.2.8.24` in this 38-byte layout (measured, 2 November 2026). The longest text the 15-byte field can hold is 14 characters, because the last byte is forced to NUL.

### 9.2 Version constants

**Table 9.2 Version constants and their use**

| Constant | Value | Use |
|---|---|---|
| Application version number | 1.2.8.0, which is 0x01020800 | Image header number and the running version for over-the-air (OTA) firmware updates |
| Application version text | "1.2.8.0", or "1.2.8.0-SYN" in the synthetic build | GET_FW_VERSION stm32FW field, and the image header string |
| Release string | "Movetrics Discovery 001.002.003 + UART4 + OTA 1.2.8.0" | Not used. The only occurrence is the definition |
| Unknown bridge version | "000.000.000" | GET_FW_VERSION esp32FW field |
| Bootloader version | 1.0.0.3, which is 0x01000003 | Returned as the bootloader's running version and written to the hand-off record. Its 0x23 reply uses the literal in Table 9.3 |

The release string contains "001.002.003", which a 2026-09-25 capture sends as its stm32FW value (Section 11). The 1.2.8.0 firmware does not send that string.

### 9.3 Bootloader reply

The FDT's bootloader also answers GET_FW_VERSION. Its version text starts with "BOOT-".

**Table 9.3 Bootloader reply to 0x23, 38 bytes**

| Bytes | Content |
|---|---|
| 0-1 | `BE EF` |
| 2 | `pa` 0, always. The application echoes the request `pa` instead |
| 3 | 0x23 |
| 4-15 | "BOOT-1.0.0.3", 12 characters. The rest of the 15-byte field is zero |
| 19-29 | "000.000.000", 11 characters. The rest of the field is zero |
| 34-35 | CRC over bytes 2 to 33 |
| 36-37 | `04 04` |

The bootloader answers 0x23 when the frame's CRC is valid. For commands other than 0x23 and 0x40 it sends no reply, and 0x40 goes to the firmware-update handler. The literal is not generated from the bootloader version constant. Both name 1.0.0.3, and a comment above the literal still names 1.0.0.1. No capture of the BOOT-1.0.0.3 reply is known.

### 9.4 Reading the field

To read the version:

1. Find a 38-byte reply that starts with `BE EF 00 23`. This assumes that your request used `pa` 0, because the application echoes it.
2. Check its CRC over bytes 2 to 33.
3. Return the 15-byte STM32 field (bytes 4 to 18) up to the first NUL.
4. Accept the bootloader's "BOOT-" text as a version too.

The earlier Python reference decodes both version fields (stm32FW and esp32FW) as text, and marks the reply as hard-coded in its reference firmware.

## 10. Serial reply (GET_SERIAL_NUMBER, 0x24)

The serial ID identifies one FDT. The SDK clients do not expose this request (Section 11).

**Table 10.1 GET_SERIAL_NUMBER reply, 28 bytes**

| Bytes | Field | Content | Evidence |
|---|---|---|---|
| 0-1 | header | `BE EF` | code |
| 2 | platform_address | Request `pa`, echoed | code |
| 3 | commandCode | 0x24 | code |
| 4-23 | serialID | 19 characters and a NUL, in a 20-byte field | code |
| 24-25 | crc | CRC over bytes 2 to 23 | code |
| 26-27 | eot1, eot2 | `04 04` | code |

The serial ID is built from the unique device ID of the FDT's STM32 microcontroller. The FDT reads 12 bytes at 0x1FFF7A10, encodes them as base64, keeps the first 16 characters, and then writes "000" and the NUL. The 16 characters of a 12-byte input need no base64 padding. A 2026-09-25 capture returns an ID of this form, ending in `000` (measured).

No test is known to check the length or the content of the 0x24 reply.

## 11. The identification sequence of 2026-09-25

This section records the six queries and replies of one real capture.

Evidence: measured, on a capture from an earlier FDT firmware image that is not identified. The capture is not included in vectors/ and is the source of the anchors (reference bytes) in `status.json` and `ota_frames.json`.

The capture holds six identification queries. The six replies total 194 bytes.

**Table 11.1 The six queries and their replies**

| # | Query | Code | Reply bytes | Reply checks, recomputed | SDK |
|---|---|---|---|---|---|
| 1 | GET_SAMPLING_RATE | 0x08 | 10 | CRC and end marker valid. Raw value 2048 | Not exposed ([Host commands](04-host-commands.md), Table 3.2) |
| 2 | GET_CHANNEL_MASK | 0x13 | 9 | CRC and end marker valid. Mask 0xFF | Not exposed |
| 3 | GET_CURRENT_CONFIG | 0x1A | 24 | CRC and end marker valid. Plate types 2 and 2 | Not exposed |
| 4 | GET_STATUS | 0x22 | 85 | CRC and end marker valid at the 85-byte positions, 81-82 and 83-84. Placeholder fields (Section 6, layout B) | Exposed (implemented) |
| 5 | GET_FW_VERSION | 0x23 | 38 | CRC and end marker valid. Text "001.002.003" and "002.005.001" | Exposed (implemented) |
| 6 | GET_SERIAL_NUMBER | 0x24 | 28 | CRC and end marker valid | Not exposed |

The version text of reply 5 is the text that an earlier reference firmware hard-codes. The 1.2.8.0 firmware cannot produce it, because its stm32FW field is its own version text. The status in reply 4 carries the placeholders "123" (serial parameters and SSID) and 1.2.3.4 (IP, mask and gateway), which 1.2.8.0 no longer sends. Its calibration factors at bytes 75 to 80 are zero. The image that produced this capture is not identified.

The SDK exposes 0x22 and 0x23 from this sequence. The 0x27 reply is specified in Section 7, but it is not in this sequence and has no vector, so the SDK does not expose it.

## 12. Checks made for this chapter

These checks show how far the statements above were verified.

- The identification capture was parsed again. It holds six replies, 194 bytes in total. The CRC and end-marker checks pass at the lengths in Table 11.1.
- The derived records in Table 3.2 were computed with the CRC routine. The routine returns 0x29B1 for the ASCII string `123456789`, the published check value of CRC-16/CCITT-FALSE, and 0xFFFF for an empty input, which follows from the initial value. The derived records are not captures.
- The earlier Python reference decoders were run over the six cases in `status.json` (see [Conformance and testing](15-conformance-and-testing.md)). The stream parser returned one status message for each 85-byte case and none for the 86-byte cases or the three-record case, with one invalid candidate for each 86-byte record. The frame decoder returned `status` for the 85-byte cases and `unknown` for the 86-byte cases. On each 86-byte record, the frame check passes at 86 bytes and fails on the first 85.
- The reply layouts of 1.2.8.0 were compared with those of 1.2.6.5, and none of the files that build them changed. The pad records, the stale-frame count, the pad version and the version constants were read again for 1.2.8.0 (Sections 7.6, 8 and 9).
