# 05. Measurement stream

Decode the 24-byte measurement frame: byte layout, units, time stamps, stream rate, placeholders, stale and lost frames, and sync event frames.

Public edition of the SDK specification. Statements are marked code (read in the firmware), measured (seen on a device) or vector (covered by the test vectors).

This chapter specifies the 24-byte measurement frame that the FDT (Force Data Terminal) sends for each detected force plate while a stream runs, at firmware 1.2.8.0. It gives the byte layout, what the six integers are computed from, and how the rate, the pacing and the host port of the frames are chosen. It also shows how the time stamp is formed, and how to tell start-up placeholders, stale frames and stalls from measurements. The **host** is the computer or phone that talks to the FDT.

The frame, the rate and the stamp grid (the evenly spaced frame times of Section 4.2) run on real FDTs: with the SDK's Python client, firmware 1.2.8.24 streamed two plates at 2,000 frames per second over three runs of 30 s, the stamps advancing at exactly 2,000 per second per plate with no gap (measured, 2 November 2026). The pad sampling and the frame latency of Section 4.8 are code and simulation (not yet measured on a device).

This chapter does not define the request and reply envelope or its CRC (checksum). For them, read [Host link framing: request, reply and stream frames](03-host-link-framing.md). For the status and health records, read [Status, health and versions](06-status-health-versions.md). Quality rules for the forces are not part of the host protocol. The six integers are newtons and newton-metres (Section 3.3).

| To do this | Read |
|---|---|
| Start and stop the stream | Section 1 |
| Decode one frame | Section 2 |
| Understand what the six numbers are | Section 3 |
| Set the rate, or find which port receives the stream | Section 4 |
| Turn stamps into time | Section 5 |
| Skip the placeholders after START | Section 6 |
| Handle stale and lost frames | Section 7 |
| Find information that the frame does not carry | Section 8 |
| Write a decoder for the incoming byte stream | Section 9 |
| Test a decoder against known frames | Section 10 |
| Read sync event frames | Section 13 |
| Work with four plates | Section 14 |

This edition has no Sections 11 and 12.

Words used in this chapter:

- **Frame**: one message of fixed layout. A stream frame holds the forces and moments of one plate at one time.
- **Stream**: the frames that the FDT sends on its own between START and STOP.
- **Plate**: one force plate. Firmware names also call it a **platform**.
- **Pad**: a sensor unit inside a plate. A single plate has one pad and a double plate has two.
- **Stamp**: the time written into a frame, counted in **ticks** of 0.1 ms since the stream started.

## 1. Scope and reading rules

Frame bytes are numbered from zero, in the order the FDT sends them. The stream has no length field, sequence number or escaping, so the only way to locate a field is the fixed layout in Section 2.

A **stream frame** in this chapter is a 24-byte frame with command code 0x01 that the FDT sends on its own, without a request, while its stream flag is set. The SDK starts the stream with command 0x01 (START) and stops it with 0x05 (STOP) (Table 3.1 of [Host commands](04-host-commands.md)). The word measurement is used only for the force and moment integers. Their units are in Section 3.3.

| To | Send these bytes | What comes back | Evidence |
|---|---|---|---|
| Start the stream | `FE ED FF FF 01 21 10 04 04` | No ACK (acknowledgement). Placeholder frames (Section 6), then measurement frames | vector |
| Stop the stream | `FE ED 00 00 05 39 9C 04 04` | The ACK `BE EF 00 05 06 AF 53 04 04` | vector |

## 2. The 24-byte frame

![The 24-byte stream frame, byte by byte, with a frame captured from a real FDT](../site/public/diagrams/frame.svg)

**Table 2.1 Stream frame layout, firmware 1.2.8.0**

| Bytes | Size | Code name | Type and wire order | Content | Evidence |
|---|---|---|---|---|---|
| 0-1 | 2 | `header` | uint16 with value 0xEFBE, so `BE EF` on the wire | Reply marker | vector |
| 2 | 1 | `platform_address` | uint8 | Plate address (the plate number). The value is 0 for a plate that has never answered | vector |
| 3 | 1 | `commandCode` | uint8 | 0x01, the START code | vector |
| 4-7 | 4 | `timeStamp` | uint32, little-endian | Plate stamp in 0.1 ms ticks (Section 5) | vector |
| 8-9 | 2 | `forceX` | int16, little-endian | Force along x, in newtons | vector |
| 10-11 | 2 | `forceY` | int16, little-endian | Force along y, in newtons | vector |
| 12-13 | 2 | `forceZ` | int16, little-endian | Vertical force, in newtons | vector |
| 14-15 | 2 | `momentX` | int16, little-endian | Moment about x, in newton-metres | vector |
| 16-17 | 2 | `momentY` | int16, little-endian | Moment about y, in newton-metres | vector |
| 18-19 | 2 | `momentZ` | int16, little-endian | Moment about z, in newton-metres | vector |
| 20-21 | 2 | `crc` | uint16, little-endian | CRC over bytes 2 to 19 | vector |
| 22-23 | 2 | `eot1`, `eot2` | `04 04` | End marker | vector |

The struct is packed (it has no padding bytes), so the offsets above are the wire offsets. The CRC is CRC-16/CCITT-FALSE over the 18 bytes from `platform_address` to `momentZ`. [Host link framing: request, reply and stream frames](03-host-link-framing.md) defines this CRC variant and how it is sent, and this chapter uses both as given there.

The layout is the one of 1.2.6.5. The frame did not change in 1.2.7.0 and 1.2.8.0. Those versions changed how the input readings are taken and how the frames are paced and stamped (Sections 3.1, 4 and 5).

Other clients use other names for the same fields. An earlier Python reference names the fields `address`, `timestamp`, `force_x` to `moment_z`. A phone client names them `address`, `tick` and a `values` array of six. The decoded field names in this chapter, and in the test vectors, are the firmware names in Table 2.1.

### Example: decode one frame

This is frame S4 of Table 10.1: `beef0101850d0300deff00000500ffff00000200b7d30404`.

| Bytes on the wire | Value | Meaning |
|---|---|---|
| `be ef` | | Header |
| `01` | 1 | Plate 1 |
| `01` | 0x01 | Stream frame |
| `85 0d 03 00` | 200069 | Stamp: 200,069 ticks, which is 20.0069 seconds |
| `de ff` | -34 | `forceX` |
| `00 00` | 0 | `forceY` |
| `05 00` | 5 | `forceZ` |
| `ff ff` | -1 | `momentX` |
| `00 00` | 0 | `momentY` |
| `02 00` | 2 | `momentZ` |
| `b7 d3` | 0xD3B7 | CRC over bytes 2 to 19 |
| `04 04` | | End marker |

The same steps in Python, with the standard library only:

```python
import binascii, struct

def decode(frame: bytes):
    """Decode one 24-byte stream frame. Returns None if it is not a valid one."""
    if len(frame) != 24 or frame[:2] != b"\xbe\xef" or frame[3] != 0x01 or frame[22:] != b"\x04\x04":
        return None
    if binascii.crc_hqx(frame[2:20], 0xFFFF) != int.from_bytes(frame[20:22], "little"):
        return None
    plate, _, stamp, *six = struct.unpack("<BBI6h", frame[2:20])
    return plate, stamp / 10_000, six  # plate number, seconds, the six integers with the FDT's signs
```

This decodes one frame. To read a live byte stream, also follow Section 9 and drop the placeholders of Section 6.

**Signs.** The six integers carry the FDT's own signs. Studio files and the SDK clients negate `forceY` and `momentX`, and keep the other four. Do the same if your numbers must match theirs. [Vocabulary, units and frames](19-vocabulary-and-units.md), section 2, gives the axes and the reason. The sign map is taken from Studio's configuration; a check with a known off-centre load is not yet measured.

## 3. What the six integers are

### 3.1 The chain from pad reply to frame

Evidence: read in the firmware code.

You do not need this section to decode a frame. It explains where the six integers come from.

Each pad sends its readings to the FDT over the pad bus. The pad bus is inside the FDT system and is not part of the host protocol. Each reply to the pad command GET_FRAME carries eight int16 channels. From 1.2.7.0, a pad on **queued samples** answers GET_SAMPLES instead, with up to eight conversions of the six channels 0, 1, 2, 4, 5 and 6 (Section 4.8). A **conversion** is one reading of the pad's analog-to-digital converter (ADC).

For each frame, the FDT computes the forces and moments from one input reading per pad, in this order.

1. It takes the input reading of each pad of the plate:
   - For a pad on queued samples, the pad's channels resampled (recalculated) to the frame's grid time, which is the instant the frame stands for (Section 4.2).
   - For each other pad, the mean of the replies received since that plate's previous frame (Section 4.8).
   - For a pad with no new data, its held reading, which is the one it already has (Section 7.1).
2. It subtracts the tare (zero offset) of that pad and channel, in 32-bit arithmetic.
3. It changes the sign of channels 1, 2, 4 and 5.
4. It saturates the result to int16, which means it limits the value to the int16 range.
5. It runs a second-order Butterworth low-pass filter on the channel, then rounds the output and saturates it to int16 (Section 4.6).
6. It combines the channels into forces and moments for the plate type (Table 3.1).
7. It multiplies each force by its plate factor and by 98, then divides by 100000. It then divides each moment by 100. The factors are set to the factory defaults at start-up and are replaced by the saved values when the flash data is loaded. The commands 0x14 and 0x15 step a factor within the limits 1 and 200 (FACTOR_MAX).
8. It casts each output to int16 without saturation. From firmware 1.2.8.24, the outputs are clipped at the int16 limit instead (Section 13).

Only channels 0, 1, 2, 4, 5 and 6 enter the outputs. Channel 3 is filtered and unused. Channel 7 is filtered and unused as a reading. In pad firmware 2 and later, channel 7 carries the **pad health word**, in which the pad reports its firmware version and faults.

For a pad on queued samples, channel 3 of the input holds the pad's conversions per second and channel 7 its health word. Both come from its latest answer that carried a conversion, and neither is resampled.

The plate type is 1 for a single plate and 2 for a double plate. The number of pads in a plate equals the plate type.

**Table 3.1 Channel use by plate type**

| Output | Single plate | Double plate (pad 1 and pad 2 terms) |
|---|---|---|
| `forceX` | channel 6 times `factorX` | channel 6 of pad 1 plus channel 6 of pad 2, times `factorX` |
| `forceY` | channel 0 times `factorY` | channel 0 of both pads, times `factorY` |
| `forceZ` | channels 1, 2, 4 and 5 summed, times `factorZ` | channels 1, 2, 4 and 5 of both pads summed, times `factorZ` |
| `momentX` | `SENSOR_FZ_OFFSET_Y_SINGLE` times (channel 5 + channel 4 - channel 1 - channel 2), times `factorZ`, divided by 100 | the outer and inner terms of Fz, with `SENSOR_FZ_OUTER_OFFSET_Y_DOUBLE` and `SENSOR_FZ_INNER_OFFSET_Y_DOUBLE`, times `factorZ`, divided by 100 |
| `momentY` | `SENSOR_FZ_OFFSET_X_SINGLE` times (channel 5 + channel 1 - channel 4 - channel 2), times `factorZ`, divided by 100 | the eight Fz terms of both pads with `SENSOR_FZ_OFFSET_X_DOUBLE`, times `factorZ`, divided by 100 |
| `momentZ` | `SENSOR_FX_OFFSET_Y_SINGLE` times channel 6, times `factorX`, divided by 100 | (Fx of pad 1 minus Fx of pad 2) times `SENSOR_FX_OFFSET_Y_DOUBLE`, times `factorX`, divided by 100 |

The `SENSOR_` names in the table are lever constants: integers fixed in the firmware. The code gives no physical meaning to them, and this chapter does not list their values.

### 3.2 Output range

Evidence: read in the firmware code.

Up to firmware 1.2.8.23, the reading path saturates but the output casts do not. A force or moment outside the int16 range therefore wraps around in the frame: a value that is too large shows up with the wrong sign. The factor limit is 200, and the arithmetic of a double plate at that factor and full-scale readings exceeds int16. No capture shows a wrap.

From firmware 1.2.8.24, the six outputs are clipped at the int16 limit instead (Section 13).

### 3.3 Units

The force integers are newtons and the moment integers are newton-metres: one count is 1 N or 1 N·m. Movetrics states these units ([Export formats: Studio files, the live stream and the Cloud API](18-export-formats.md), section 1). The hardware maker's scale for the analog outputs, which are made from these same integers, is also given in newtons and newton-metres per volt ([Analog outputs](23-analog-outputs.md)). The firmware code does not explain the scaling constants 98 and 100000. [Vocabulary, units and frames](19-vocabulary-and-units.md) gives the names, units and signs that every client uses.

## 4. Rate, pacing and port selection

### 4.1 The stream rate is the filter sample rate

Evidence: read in the firmware code.

To set the stream rate, send SET_FILTER (command 0x1C, [Host commands](04-host-commands.md)) with a filter cutoff and a sample rate. The SDK clients do this when you set the rate (`set_rate` in Python, `setRate` in TypeScript).

The stream rate for each plate is the filter sample rate, rounded to an integer and clamped to 50 to 2000 frames per second.

- The filter sample rate defaults to 500 (1,000 from firmware 1.2.8.8).
- SET_FILTER replaces it, and the cutoff must stay below half of it.
- Do not use GET_SAMPLING_RATE to find the stream rate. It returns a stored number that does not drive the stream (Table 3.2 of [Host commands](04-host-commands.md)).

The filter runs once for each frame that the plate sends, so 500 times per second per plate at a rate of 500. SET_FILTER therefore sets the stream rate as well as the filter: the frame rate follows its sample rate (in samples per second, SPS), up to 2,000. In every build except the synthetic build of Section 4.9, the FDT's main loop reads the rate on every pass.

### 4.2 Frames on one grid, and the backlog cap

Evidence: read in the firmware code. The grid runs on real FDTs: at 2,000 frames per second, firmware 1.2.8.24 stamped two plates at exactly 2,000 frames per second each with no gap (measured). The backlog cap is not yet measured on a device.

The **grid** is the timetable of frame times: evenly spaced instants, one per frame. All plates share it, and it is paced by the crystal, not by the speed of the FDT's main loop. The **backlog cap** limits how many late frames are sent after a stall.

In the normal build of 1.2.8.0, which is every build except the synthetic build of Section 4.9:

- Frame m of every plate is for TIM2 tick m times 10,000 divided by the rate, rounded to the nearest tick. TIM2 is the timer that counts the stamps (Section 5.1).
- The grid steps 20 ticks at 500 frames per second, 10 ticks at 1,000 and 5 ticks at 2,000.
- Each plate keeps the index and the tick of its next frame.
- A frame falls due once its grid time lies at least the frame latency in the past, measured on the processor's cycle counter (Section 5.7). The latency is a fixed wait for the pad data. It is set in Section 4.8, and it is 0 while queued pad samples are off.

At the start of a stream, and after a change of rate, a plate's next frame is the newest frame whose time lies at least the latency in the past, but never a frame at or before the plate's last stamp.

**After a stall.** When the next frame is late by two or more whole frame periods, the plate's index moves forward by one less than that number of periods. A plate therefore has at most two frames due at once after a stall. The frames it moved past are never calculated or sent, so their grid times are missing from the plate's stamps.

In 1.2.6.5 the normal build counted frame slots from `timestamp` instead. The synthetic build keeps that counter (Section 4.9).

### 4.3 Scheduling in the main loop

Evidence: read in the firmware code.

The FDT's main loop polls the pads and sends frames, once each per pass. On each pass, the frame sender:

1. reads the rate;
2. prepares the resampling kernel for that rate (Section 4.8);
3. visits the plates in turn, starting after the plate it visited last;
4. sends the first frame that is due, and returns.

It therefore sends at most one frame per pass. A code comment gives the reason as keeping the pace of the plate polling.

A plate that is not detected is skipped without a frame. When both plates are present, the turn alternates between them, so the frames alternate: plate 1, then plate 2.

### 4.4 Pad polls and frames run on one loop

Evidence: read in the firmware code, and one lab figure (measured, earlier builds).

The same loop also polls the pads. A pad that is polled with GET_FRAME is polled as it was before 1.2.7.0. After a GET_FRAME poll, the next poll falls due 700 microseconds later, because the gap and the minimum after an answer are both set to that value.

Each frame of such a pad's plate uses the replies received from that pad since the plate's previous frame. Two kinds of reply are not added: a reply whose readings are all zero, and any reply after the pad's count reaches 65,535.

A code comment gives about 320 new samples per second per pad, and a lab record gives the same figure. That is less than 500 frames per second per plate, so some frames find no new reply from a given GET_FRAME pad and are stale (Section 7.1).

A pad on queued samples is polled as Section 4.8 describes, and gives a reading at each frame's own time. The share of stale frames on 1.2.8.0 was not measured.

### 4.5 The stream goes to the port that started it (from 1.2.8.28)

Evidence: read in the firmware code, and a host test in software. Not yet measured on hardware.

A **port** is one of the FDT's two host links, USB or Bluetooth ([Transports](02-transports.md)). Which port receives the stream depends on the firmware version.

**From firmware 1.2.8.28**, the FDT sends stream frames on the port whose START (or SET_CALIBRATION) it accepted. Replies still go to the port that asked.

- While a stream runs, or while a START waits for an edge on SYNC IN (the sync input, Section 13), the other port gets answers to seven queries only: GET_SAMPLING_RATE, GET_CHANNEL_MASK, GET_STATUS, GET_FW_VERSION, GET_SERIAL_NUMBER, GET_PAD_HEALTH and GET_SYNC_MODE.
- Every other command from the other port gets NACK 8 (a refusal, ERR_UNEFFECTIVE_COMMAND) and changes nothing.
- Without a stream, any port may send commands.
- A host that disappears without sending STOP keeps the stream until that host stops it or the FDT restarts.

If your client gets NACK 8 to START or STOP, tell its user that another host may own the stream. The Python and TypeScript clients say so in their error message.

The host test replays the case this rule is for: the USB host streams, a Bluetooth client asks a question, and its bridge then sends STOP. The question is answered on Bluetooth, the STOP gets NACK 8 there, and the frames stay on USB.

**Up to firmware 1.2.8.27**, the FDT sends stream frames on the active port. An accepted command sets the active port to the port it arrived on, and that port stays selected until the next accepted command. A request that the FDT does not accept leaves the previous port selected. The stream therefore moves to whichever host port last sent a valid command: if a second host sends any valid query while another host streams, the second host takes the stream.

### 4.6 The filter runs once per calculated frame

Evidence: read in the firmware code.

The filter state of each plate, pad and channel advances once per calculated frame. The filter's time base is therefore frames, not timer ticks:

- A frame is calculated before it is sent. A frame that is then dropped because the transmit buffer (the TX ring) is full has still advanced the filter.
- A grid frame skipped after a stall is never calculated, so it does not advance the filter.

The size of the effect after a stall was not measured.

### 4.7 The stream-rate rule, stated and checked

The stream-rate rule has four parts:

- The stream carries one frame per due slot at the filter sample rate, for each plate.
- It never sends more than two frames behind schedule.
- A plate with no new data computes its frame from its held reading again (Section 7.1).
- A full TX ring drops frames, with no retry.

The 1.2.8.0 code supports each part, with the grid times of Section 4.2 as the due slots (code). The stream does not report a drop or a stale frame to the host (Section 8). The grid pacing runs on real FDTs: two plates at 2,000 frames per second each, with no gap in the stamps (measured, Section 4.2). The two-frame backlog cap and the drop on a full TX ring are not yet measured on a device.

### 4.8 Queued pad samples and the frame latency (1.2.7.0 and 1.2.8.0)

Evidence: read in the firmware code and checked by simulation; not yet measured on a device.

This section explains why a frame reaches the host several milliseconds after the time in its stamp.

A pad on **queued samples** sends every conversion it made since its previous answer, not only its latest reading. While the stream runs, the FDT polls a pad with the pad command GET_SAMPLES instead of GET_FRAME when all of these are true:

- The pad's health word reports pad firmware code 11 or later. Code 11 is pad application 2.8.
- The pad is running normally, with no reset wanted.
- Its count of polls missed in a row is below three.
- The pad-sample debug command 0x63 has not turned the mode off.

**Polling.**

- A poll counts as missed only when the next poll of that pad is sent. A pad that stops answering therefore gets four GET_SAMPLES polls without an answer, and the fifth poll is GET_FRAME.
- Each answer carries the conversions since the pad's previous answer, up to eight.
- The FDT polls the next pad as soon as an answer is in, plus a 50 microsecond guard, or after 900 microseconds without an answer.
- It polls the same pad at most once per millisecond.

**Resampling.** For each frame, the FDT computes the six measured channels of such a pad at the frame's grid time, from the pad's conversions around that time. It does this with a windowed-sinc kernel (a set of weights) built for the frame rate. The pad makes 1,953.125 conversions per second by default. The FDT rebuilds the kernel in its main loop when the frame rate or the ADC clock divider changes, and the boot code builds it for the boot rate.

**Latency.** A frame waits until the last conversion that its kernel needs can have arrived. The wait is the sum of:

- half the kernel length, in conversion periods;
- 2.5 periods, for the delay that the code assigns to each conversion's value;
- 5 milliseconds of margin.

| Frame rate (frames per second) | Conversions in the kernel | Wait given in a code comment |
|---|---|---|
| 743 and up | 16 | 10.4 ms |
| 372 up to 743 | 24 | 12.4 ms |
| Below 372 | 32 | 14.5 ms |

The waits in the table follow from the sum above with one conversion every 512 microseconds.

At 500 frames per second (the default up to firmware 1.2.8.7; 1.2.8.8 and later default to 1,000), a frame therefore leaves the FDT about 12.4 ms after its grid time. The wait applies to every plate while the mode is on, including a plate whose pads are all on GET_FRAME. After START, the first frame of each plate is frame 1, which falls due one grid step plus the latency after the stream starts.

**What the latency affects.** The latency delays when a frame leaves the FDT, not what its stamp says: the stamp stays the frame's grid time. A host that times by stamps therefore does not see the latency. Anything that uses a frame when it arrives does see it: a live display, the analog outputs (Section 4.10) and a clock map fitted to arrival times ([Recording next to EMG, cameras and a second FDT](22-lsl-and-sync.md)).

**Turning the mode off.** Do not send the pad-sample debug command 0x63: it is a factory-test command (Table 3.5 of [Host commands](04-host-commands.md)). With parameter 0 it turns queued samples off in RAM; every pad is then polled with GET_FRAME, and the latency is 0. Parameter 1 turns them on again, which is the state after a reset. A plate stays stamped on the grid until the stream stops, even after its pads leave queued samples (Section 5.2).

The queued samples and the frame latency come from the code and from host tests that run the shared queue and resampler code on a model of the bus (not yet measured on a device). The grid pacing runs on real FDTs (Section 4.2).

### 4.9 The synthetic build

Evidence: read in the firmware code.

The synthetic build is a firmware build that tests the transport. It is built with a fixed synthetic frame rate, and its frames carry counters, not measurements. It reports the version 1.2.8.0-SYN. This chapter calls every other build the **normal build**, however it is signed.

The synthetic build:

- sets both plates to single plates at boot;
- polls no pad during a stream;
- calls the frame sender eight times per pass;
- uses the build-time rate, with the lower clamp only;
- stamps each frame with the frame count times 10000 divided by the rate times the number of detected plates.

It paces frames with the slot counter of 1.2.6.5. The slots due are `timestamp` times the rate times the number of detected plates, divided by 10000. A frame is due while the frames sent are fewer than the slots, and the count is moved up so that at most two frames are owed.

A code comment gives the reason for pacing: free-running, the rate depended on loop timing, at about 626 frames per second per plate, which shifted the filter cutoff and overran the BLE bridge.

### 4.10 Analog outputs

Evidence: read in the firmware code.

In the normal build, calculating a frame also updates that plate's [analog outputs](23-analog-outputs.md), but only on every n-th frame. Here n is the stream rate divided by 500 (DAC_UPDATE_MAX_HZ), rounded up. At 500 frames per second and below, every frame updates the outputs, and at 1,000 every second frame does.

A code comment gives the reason: the eight SPI writes to the output converter cost about 0.1 ms, which at 1,000 frames per second and more would hold up the plate polling. The update writes nothing while ANALOG_ENABLE has the outputs off. The count restarts with each stream.

The outputs are written when the frame is calculated, so with queued samples they lag the signal by the latency of Section 4.8. For comparison, the lag in 1.2.6 was 4 to 5 ms (a design estimate, not measured here). A low-pass filter adds its own delay to the outputs, and no SYNC IN edge reaches them ([Analog outputs](23-analog-outputs.md), section 23.4).

## 5. Stamps

A stamp is the time of a frame's data, in ticks of 0.1 ms, counted from the start of the current stream. To get seconds, divide the stamp by 10,000.

### 5.1 The timer

Evidence: read in the firmware code.

The stamp counter is called `timestamp`. While the stream runs, the interrupt of the timer TIM2 adds one to it on each update. Otherwise it is zero. The timer is set with a prescaler of 83 and a period of 99. With a TIM2 clock of 84 MHz, that is 10 kHz, so one tick is 0.1 ms. The 84 MHz timer clock was not measured.

The earlier Python reference uses the same tick. Its comment says that a device tick derived from the source is 100 microseconds, and its capture summary records the same value as an inferred assumption.

### 5.2 The plate stamp

Evidence: read in the firmware code; not yet measured on a device.

From 1.2.8.0, the way a release build stamps a frame depends on how the plate's pads are polled. A plate is either on the grid or off it.

**A plate on the grid.** A plate goes on the grid once any of its pads is on queued samples when one of its frames is built, and it stays on the grid until the stream stops. Its stamp is the grid tick of the frame. The readings of a pad on queued samples are resampled to that time (Section 4.8), so the stamp is the time that the data describe. At 500 frames per second the stamps are 20, 40, 60 and so on, and two plates on the grid carry the same stamps.

**A plate off the grid.** Any other plate is stamped as before 1.2.8.0:

1. For each pad that answered, the FDT takes the rounded mean of the timer values stored when the pad's replies were parsed (the per-pad mean tick).
2. The plate stamp is the mean of these per-pad mean ticks, truncated to an integer.
3. When no pad of the plate answered since the previous frame, the stamp is the timer value at the moment the frame is built.

Either way, the stamp lies on the same 0.1 ms timeline as the timer. It is not the send time, except for a stale frame of a plate off the grid, which is stamped when it is built. A frame is sent at least the latency of Section 4.8 after its grid time. The synthetic build stamps its frames from the frame count instead (Section 4.9).

### 5.3 Monotonic rule

Evidence: read in the firmware code.

Within one stream, the stamps of one plate are strictly increasing. To guarantee this, the FDT replaces a stamp that is not greater than the previous frame's stamp with that previous stamp plus one. The rule is not applied to the first frame after a start, because the previous stamp is zero then.

The rule applies to grid stamps and to stamps from reply ticks alike. Grid stamps of one plate rise by one grid step per frame, or by more after skipped frames (Section 4.2). Do not assume any order between the stamps of the two plates. The one exception: two plates on the grid carry the same stamp for the same frame index.

### 5.4 Receipt tick and poll tick

Evidence: read in the firmware code and checked by simulation.

This section matters only if you need to know exactly which instant a stamp stands for.

**Off the grid** (stamped from reply ticks, Section 5.2), the code stores the timer value when a reply is received, after the reply has been parsed. Two code comments say that such a stamp is the time of the poll. A third comment calls it the mean time of the pad replies used. The difference between poll and receipt is the reply latency, which the code does not measure.

**On the grid**, the stamp is the frame's own time, and the conversions around it are placed in time from the pads' answer timing. A simulation puts every such stamp about 40 microseconds late and the pads up to about 50 microseconds apart while the estimate settles. That is a model with estimated pad latencies, not a measurement.

### 5.5 Restart and wrap

Evidence: read in the firmware code.

**Restart.** The timer is zero while the stream is off, and the per-plate stamp and grid state is cleared when the stream stops. Each START after a STOP therefore starts again near zero. Treat the start of each stream as a new segment (a separate timeline). The stamps alone do not show the break, because the new stream's stamps can pass the old last stamp.

**Wrap.** The stamp is 32 bits. The counter wraps back to zero after 2^32 ticks, which is 429,496.7296 seconds.

### 5.6 Host unwrap

Evidence: read in the code of the reference decoders.

To **unwrap** a stamp is to turn the 32-bit value into one that keeps growing past a wrap. The reference decoders compare each stamp with the previous stamp of the same plate, and give it one label:

- A repeat is `duplicate_timestamp`.
- A backward step larger than 2^31 is `wrap`. The decoder adds 2^32 to the unwrapped value.
- Any other backward step is `reset_or_out_of_order`, and it starts a new segment.
- A forward step is `forward`.

A nine-frame synthetic example records the expected labels (Section 10.4).

### 5.7 Grid time and the cycle counter

Evidence: read in the firmware code.

This section describes how the FDT keeps the grid. A host does not need it.

The grid of Section 4.2 is kept on the cycle counter, which counts the clock cycles of the FDT's processor and is enabled by the boot code. On each TIM2 tick, the interrupt records the cycle count and keeps the earliest back-projection of tick 0 of the stream: its earliest estimate, counted back from the current tick, of the cycle count at tick 0. A code comment gives the ground: TIM2 counts the core clock, so tick k is at tick 0 plus k times 8,400 cycles, and interrupt latency only makes a tick look later.

The conversion from a tick to a cycle count is limited to ticks within about 25 seconds of now. The conversion back gives the tick of a recent cycle count, never less than 1. A comment says that the cycle counter wraps after 51 seconds at 84 MHz. The grid code converts only times near the current time.

The 8,400 cycles per tick hold only for an 84 MHz timer clock, and no host test compiles the timer code.

## 6. Start-up placeholders

After START, the FDT first sends placeholders: frames with stamp 0 that are not measurements. Drop every frame whose stamp is 0 (Section 6.4).

### 6.1 What START sends

Evidence: read in the firmware code.

From 1.2.6.6, START does the following, in order:

1. It looks for the plates again (the platform redetection). When a plate is missing, it sweeps for it again and, within the first 8 seconds of uptime, waits for it.
2. It tares (zeroes) any detected plate that has never been tared. The details are in Section 3.8 of [Host commands](04-host-commands.md).
3. It sends two placeholder frames, and then sets the stream flag.

There is one placeholder for plate address 1 and one for plate address 2, whether or not that plate was detected. Each has `timeStamp` 0. Its `platform_address`, forces and moments are copied from the FDT's record of the plate (the platform structure) at the time the frame is sent. The placeholder for a plate that has never answered therefore has `platform_address` 0. Its force and moment fields hold whatever the structure last held.

START sends no ACK, so these frames are the only sign that START worked.

### 6.2 What a capture shows

Evidence: measured, on a capture of an earlier firmware. The capture is not included in vectors/.

The capture's first two frames are these placeholders: index 0 is plate 1 and index 1 is plate 2, each with stamp 0 (Section 10.1, S1 and S2). They are the only frames with stamp 0 in the 19,057-frame capture. Their forces are small non-zero values, which the code does not reset at START.

### 6.3 Placeholders in the middle of a stream

Evidence: read in the firmware code.

A START that arrives while a stream runs is accepted, except during a firmware update. Such a START:

- sends the two zero-stamp placeholders again;
- does not reset the timer, the grid or the stamp state, which are reset only while the stream is off;
- clears the pad means and drops the queued conversions;
- runs the platform redetection, so with a plate missing or never tared, the stream pauses while the FDT sweeps or tares (Section 6.1, Section 7.4).

A host therefore sees zero-stamp frames after measured frames on the same timeline. The SDK clients do not currently send START while a stream runs.

### 6.4 Host rule

Treat every frame with stamp 0 as a placeholder, wherever it occurs. It is not a measurement, and it marks a segment break for the unwrap in Section 5.6.

Do not limit this check to the frames that arrive before a plate's first non-zero stamp. A decoder that does so reports a later zero stamp as a measurement in a new segment.

## 7. Stale frames, drops and stalls

| Problem | What happens | How a host notices it |
|---|---|---|
| Stale frame (Section 7.1) | The frame is sent, but no pad of the plate had new data for it | Not from the frame. GET_PAD_HEALTH counts stale frames |
| Drop (Section 7.3) | A frame is not sent because the transmit buffer is full | A gap in the plate's stamps |
| Stall (Section 7.4) | The FDT is busy and builds no frames | A jump in the stamps |

### 7.1 Stale frames

Evidence: read in the firmware code.

A frame is **stale** when no pad of its plate has new data for it. The frame then takes the held reading of each pad.

- A pad on GET_FRAME has no new data when no reply arrived since the plate's previous frame. The FDT then uses the pad's latest reading.
- A pad on queued samples has no new data when the resampler finds no conversion near the frame's time. Its readings then stay the newest ones received.
- A value that the resampler fills from some of the conversions counts as new data.

The forces are still calculated from the held readings, and the plate's stale counter goes up by one. The stamp of a stale frame is the grid tick for a plate on the grid, and otherwise the timer value when the frame is built (Section 5.2). GET_PAD_HEALTH reports the counter for each plate.

The held reading passes through the filter as a new input. A stale frame's forces are therefore the filter's next output for the held input. They are not a copy of the previous frame's forces. The frame carries no mark that it is stale (Section 8).

A pad counts as not answering when its last reply is more than 50 milliseconds old while the stream runs. That is a health flag, described in [Status, health and versions](06-status-health-versions.md).

### 7.2 Zero replies

Evidence: read in the firmware code.

A reply whose eight channels are all zero is not added to the mean, but it does overwrite the held reading of that pad. A frame that finds no non-zero reply since the previous frame therefore uses the zeros as its input.

This happens when a pad boots: a booting pad answers with zeros for about 1.7 seconds. A pad on queued samples that restarts stops answering GET_SAMPLES. After four polls in a row without an answer it is polled with GET_FRAME again, so its zero replies take this path too (Section 4.8). The frames sent during that time were not observed.

### 7.3 Drops at the TX ring

Evidence: read in the firmware code.

The **TX ring** is the FDT's 4096-byte transmit buffer. A stream frame that finds it full is dropped at once. The FDT counts the drop, but no reply reports the counter. A host sees a drop only as a gap in the plate's stamps, unless it uses the DROPPED event of firmware with sync (Section 13). How often drops happen was not measured.

### 7.4 Stalls and gaps

Evidence: read in the firmware code; not yet measured on a device.

No frame is built while the FDT's main loop is busy with another command. After such a stall, the stamps jump across it, and at most two owed frames are sent (Section 4.2).

SET_TARE (command 0x1B, which zeroes the plates again) is one such command: it blocks the main loop, and the stream pauses for its duration. The code says so: "the stream simply pauses for its ~0.3-4 s while the stream clock keeps running; frames resume with later stamps".

A tare also has two effects on the frames that follow it:

- It clears the filter state, so the first frames carry a settling transient (the filter output is still moving towards the true value).
- It drops the queued conversions, so the first grid frames can find no conversion near their time and become stale frames (Section 7.1). How many frames that affects was not measured.

### 7.5 SET_FILTER during a stream

Evidence: read in the firmware code; not yet measured on a device.

SET_FILTER is accepted while a stream runs. The new rate applies at the next pass of the main loop, because the frame sender reads the rate on every pass.

When the new rate differs from the rate of the grid, every plate restarts on the grid of the new rate. Its next frame is the newest frame of the new grid whose time lies at least the latency in the past, and never a frame at or before the plate's last stamp.

The resampling kernel and the latency are rebuilt for the new rate in the same pass. A code comment puts that at a few milliseconds of float work. A change of rate therefore leaves a gap in the stamps of up to about one frame period, plus the rebuild time, plus any fall of the latency. No gap beyond a few frames is expected; this has not been measured yet.

In 1.2.6.5, a lower rate left no frame due until the slot count caught up with the frames already sent. A change from 500 to 250 frames per second ten minutes into a stream gave ten minutes with no frames. Only the synthetic build keeps that counter (Section 4.9).

**Filter state.** Only a cutoff of 0 resets it: that cutoff turns the filter into a bypass, and entering bypass resets the filter. A nonzero cutoff changes the coefficients without a reset, so a filter that leaves bypass starts from the zero state that the bypass left. The frame has no field that marks either change (Section 8).

### 7.6 STOP

Evidence: read in the firmware code.

STOP sends its ACK before it clears the stream flag. The frame loop runs only while the flag is set, so no frame is built after the flag clears. Frames already queued on the same port are ahead of the ACK in the TX ring.

A host that waits for the STOP ACK has therefore received every frame that was queued on that port before the ACK. A frame that found the TX ring full was dropped and never queued, so the host did not receive it (Section 7.3). The ACK itself is dropped if the ring stayed full for 50 milliseconds.

With queued samples on, the frames whose grid times lie within the latency before STOP are not yet due when the flag clears, and they are never sent (Section 4.8).

## 8. What the stream does not carry

The 24-byte frame has no quality field. Nothing in it marks a sample as stale or as coming from a pad that did not answer. The one marker is stamp 0, which means a placeholder (Section 6.4).

**Table 8.1 Information that is not in the 24-byte frame**

| Information | In the stream | Where it is instead |
|---|---|---|
| Quality or validity flag | No field | Error bits in GET_STATUS and flags in GET_PAD_HEALTH |
| Stale-frame mark | No | Cumulative counter per plate in GET_PAD_HEALTH |
| Sequence number | No | Stamp only |
| Number of replies averaged into a frame | No | Counted in the pad link state for a pad on GET_FRAME. For a pad on queued samples the resampler counts exact, filled and missing values, and no reply reports those counters |
| Pad identity inside a plate | No, only values for the whole plate | The per-pad readings are not sent |
| Raw pad channels | No, only forces and moments | Not sent by any command |
| Channels 3 and 7 | No | Not used by the outputs (Section 3.1) |
| Epoch or wrap count | No, 32 bits only | Host unwrap (Section 5.6) |
| Count of dropped frames | No | The counter exists and no reply reports it. Firmware with sync can report drops in event frames (Section 13) |
| Physical unit | No | Fixed: newtons and newton-metres (Section 3.3) |
| Plate type and pad count | No | GET_CURRENT_CONFIG |

For quality information, a host can only use the status records and the 120-byte GET_PAD_HEALTH reply, described in [Status, health and versions](06-status-health-versions.md).

## 9. Decoding a byte stream

### 9.1 Procedure

Evidence: read in the code of the reference decoders.

1. Buffer the bytes as they arrive. Do not cut the buffer on `04 04` (Section 9.2).
2. Search for `BE EF`. Discard the bytes before it. If the buffer ends in `BE`, keep that byte, because the next read can complete the header.
3. Read `commandCode` at offset 3. For 0x01 the frame is 24 bytes. The same byte stream also carries replies to your requests, which have other command codes and lengths ([Host link framing: request, reply and stream frames](03-host-link-framing.md), section 3.6). With sync modes on, it also carries event frames (code 0x0E, also 24 bytes, Section 13).
4. Wait for 24 bytes. Check that bytes 22 and 23 are `04 04`, and that the CRC at bytes 20 and 21 equals the CRC over bytes 2 to 19.
5. If a check fails, count a rejected candidate, discard one byte and search again.
6. If both checks pass, take the plate from byte 2, the stamp from bytes 4 to 7 and the six integers from bytes 8 to 19. The phone client accepts plates 1 and 2 and reports any other value as an anomaly. Firmware with four plates also uses 3 and 4 (Section 14).
7. Classify the stamp as in Section 5.6, and mark zero stamps as placeholders as in Section 6.4.

### 9.2 Splitter hazard

Evidence: read in the firmware code, and a count over a capture (measured).

Do not find the end of a stream frame by searching for `04 04`. Take the length from the command byte and check the CRC. A parser that works this way is not affected by the hazard below.

The FDT's own receive splitter, which reads what a host sends, ends a message at the first two consecutive `04` bytes. In a stream frame, that pair can appear before the real end. When the CRC high byte is `04`, bytes 21 and 22 are `04 04`, because byte 22 is `eot1`. A splitter that uses the FDT's rule ends the message after byte 22. The final `04` at byte 23 then starts the next message, which carries it as a stray first byte. [Host link framing: request, reply and stream frames](03-host-link-framing.md) gives the framing rule for CRC bytes.

In the capture of Section 10.2, 82 of the 19,057 frames have this CRC high byte. Only one frame has a `04 04` pair inside bytes 0 to 21: capture index 16298, at offset 391152, has CRC `0x0404`, so its pair is at bytes 20 and 21. The rule ends that message after byte 21, so bytes 0 to 21 form one message, and the end marker at bytes 22 and 23 forms a two-byte message of its own. The frame is therefore not delivered whole.

Frame 169 (capture index 169, offset 4056) is one example of the CRC-high-byte case, and Table 10.1 does not list it.

## 10. Worked frames and the capture

### 10.1 Worked frames

Use these frames to test your decoder.

**Table 10.1 Decoded stream frames**

| Frame | Source | Wire bytes | `platform_address` | `timeStamp` | forces X, Y, Z | moments X, Y, Z | `crc` on the wire | Evidence |
|---|---|---|---|---|---|---|---|---|
| S1 | capture index 0, offset 0 | `beef010100000000f9ff06000700000000000000189e0404` | 1 | 0 | -7, 6, 7 | 0, 0, 0 | `18 9E`, 0x9E18 | vector |
| S2 | capture index 1, offset 24 | `beef020100000000f9ff12000f00feffffff000063760404` | 2 | 0 | -7, 18, 15 | -2, -1, 0 | `63 76`, 0x7663 | vector |
| S4 | capture index 19,056, offset 457344 | `beef0101850d0300deff00000500ffff00000200b7d30404` | 1 | 200069 | -34, 0, 5 | -1, 0, 2 | `B7 D3`, 0xD3B7 | vector |
| Test frame | the firmware's transport test, computed | `beef010140e2010085ff0000c801000000000000064c0404` | 1 | 123456 | -123, 0, 456 | 0, 0, 0 | `06 4C`, 0x4C06 | code |

The capture is a recording from an earlier firmware. It is 457,368 bytes, with no CRC failures, and it is not included in vectors/. The Test frame is the frame that the firmware's transport test builds for platform 1 with `platform_address` 1, `forceX` -123, `forceZ` 456 and `timeStamp` 123456. The struct is zero-initialised, so `forceY` and the moments are 0. The test asserts the length and the CRC only.

Twelve decoded records were prepared for conformance tests. Three are stream frames (S1, S2 and S4). The other nine are replies from identification captures. The nine replies were not decoded again for this edition.

### 10.2 Capture census

Evidence: measured, on a recording from an earlier firmware.

In this table, **steady** frames are all frames except the placeholders.

**Table 10.2 Census of the capture**

| Measure | Value |
|---|---|
| Length | 457,368 bytes, which is 19,057 frames of 24 bytes |
| Header, command, end marker | `BE EF`, 0x01 and `04 04` in every frame |
| CRC failures | 0 |
| Plate 1 frames | 9,529, of which 9,528 are steady |
| Plate 2 frames | 9,528, of which 9,527 are steady |
| Zero stamps | 2, at indexes 0 and 1 |
| Plate alternation | Strict: plate 1 at even indexes, plate 2 at odd indexes |
| Steps between steady frames, plate 1 | 9,527, all 21 ticks |
| Steps between steady frames, plate 2 | 9,525 of 21 ticks, one of 22 ticks at index 17,543 |
| First step after the placeholder | 2 ticks for plate 1 (index 2), 12 ticks for plate 2 (index 3) |
| Frames with CRC high byte `04` | 82 (Section 9.2) |
| Gaps of two or more slots | None: no step other than 21 or 22 in steady frames |
| Plate 1 span | Stamp 0 to 200,069 ticks, which is 20.0069 seconds |
| Wall duration and rates | 20.0106893 seconds; 476.2 frames per second per plate; 952.3 frames per second in total |

The step of 21 ticks is 2.1 ms, which gives 476.2 frames per second per plate. This is the rate of that earlier firmware. The 1.2.8.0 grid gives 500 frames per second per plate, which is one frame every 20 ticks for each plate, and two plates on the grid carry the same stamps (Sections 4.1, 4.2 and 5.2).

The capture's two plates do not share stamps: their first stamps after the placeholders are 2 and 12 ticks. The capture's firmware is not identified here, and the cadence difference is not explained. The earlier reference notes record the observed delivery of about 476 frames per second per platform.

### 10.3 Which build produced the capture

The firmware build that produced the capture is not known. The earlier reference gives the observed behaviour a profile name, and states that the name does not prove which firmware build was deployed. The capture obeys the 24-byte layout in Table 2.1 in every frame. Only the layout is shared with 1.2.8.0.

### 10.4 Timestamp example

Evidence: read in the code of a client test.

A nine-frame synthetic example (216 bytes) records the labels that a decoder should give (Section 5.6). It holds 9 messages, 9 samples, 0 invalid candidates and 0 discarded bytes. The labels are:

- `initial`: plate 1 and plate 2 at stamp 0.
- `forward`: plate 1 at 20, plate 2 at 21.
- `duplicate_timestamp`: plate 1 at 20 again.
- `forward`: plate 1 at 4294967294.
- `wrap`: plate 1 at 3, unwrapped to 4294967299.
- `reset_or_out_of_order`: plate 2 at 19, a new segment.
- `forward`: plate 2 at 20 in segment 1.

The values are synthetic. Frame 6 has CRC high byte `04`, which is the splitter case of Section 9.2.

## 13. Event frames (firmware with sync)

An event frame is a second kind of 24-byte frame. It reports a signal change on the sync jack, or an event such as saturation or dropped frames. Tell it apart from a plate frame by byte 2 (0xFD) and byte 3 (0x0E).

Evidence: code and vectors. A real FDT with the sync jack answered GET_SYNC_MODE (firmware 1.2.8.24, measured); event frames on a device are not yet measured.

The FDT sends event frames only when a host sets SET_SYNC_MODE 0x28 with bit 0x08 EVENT_FRAMES or 0x20 SATURATION_EVENTS ([Host commands](04-host-commands.md), section 3.9).

One change in 1.2.8.24 reaches every host: the six outputs are clipped at the int16 limit instead of wrapping around at the conversion of Section 3.2 (decided on 28 October 2026). Apart from that, a host that never sends 0x28, Movetrics Studio among them, receives exactly the stream of 1.2.8.22.

### 13.1 Why a separate frame

A lab lines up the plates with EMG, cameras and a second FDT through edges (signal changes) on the sync jack. Three problems need three answers:

- where the recordings start relative to each other (a shared edge);
- how fast two crystal clocks drift apart (typically 20 to 50 ppm, so 18 ms or 36 samples at 2000 Hz after 10 minutes at 30 ppm; inferred from crystal tolerances, not measured on the FDT);
- gaps in the stream.

An edge that has its own frame:

- gives its time to the microsecond instead of to the nearest measurement frame;
- costs nothing while no edge happens;
- leaves the 24-byte measurement frame untouched.

Its stamp uses the same 0.1 ms time base as the plate frames, so alignment survives lost frames: the stamp is the time, not a count of frames.

### 13.2 Layout

**Table 13.1 Event frame, 24 bytes**

| Bytes | Field | Type | Content |
|---|---|---|---|
| 0-1 | header | `BE EF` | as a stream frame |
| 2 | address | uint8 | 0xFD: the FDT itself, not a plate. A decoder that reads byte 2 as a plate number must skip it; Movetrics Studio logs an unknown platform and ignores the frame |
| 3 | code | uint8 | 0x0E STREAM_EVENT |
| 4-7 | stamp | uint32 LE | 0.1 ms tick of this stream at the event (nearest tick) |
| 8 | type | uint8 | Table 13.2 |
| 9 | source | uint8 | 0 for SYNC IN 1 and SYNC OUT 1 (the only jack lines the firmware knows); the plate address for saturation |
| 10-13 | counter | uint32 LE | per type, Table 13.2; a gap in it means event frames were lost |
| 14-15 | offset | int16 LE | microseconds from the stamp's tick to the edge (within plus or minus 50 us; earlier for the edge that started the stream) |
| 16-17 | detail | uint16 LE | per type |
| 18 | mode | uint8 | the mode bits in force |
| 19 | reserved | uint8 | 0 |
| 20-21 | crc | uint16 LE | CRC-16/CCITT-FALSE over bytes 2 to 19, as a stream frame |
| 22-23 | end | `04 04` | |

Edge time in seconds = (stamp x 100 + offset) / 1,000,000, in the same clock as every plate frame's stamp.

In Table 13.2, the "Sent when" column names the mode bit that must be set.

**Table 13.2 Event types**

| Type | Name | Counter | Detail | Sent when |
|---|---|---|---|---|
| 1 | SYNC_IN_RISE | accepted SYNC IN edges since boot | 0 | EVENT_FRAMES, stream running |
| 2 | SYNC_IN_FALL | as type 1 | 0 | as type 1 |
| 3 | SYNC_OUT_RISE | SYNC OUT edges the FDT drove since boot | 0 | EVENT_FRAMES and MASTER_OUT or PULSE_TRAIN, stream running |
| 4 | SYNC_OUT_FALL | as type 3 | 0 | as type 3 |
| 5 | ARMED | SYNC IN edges so far | arm timeout, minutes | EVENT_FRAMES, START in START_ON_RISE mode; stamp 0 |
| 6 | TRIGGER_START | the counter of the edge that started the stream | 0 | EVENT_FRAMES, after that edge's type 1 frame; same stamp and offset |
| 7 | SATURATION | episodes on this plate in this stream | channels out of range now: bits 0-5 fx fy fz mx my mz beyond int16 (the frame carries the clipped limit), bit 6 a pad channel clipped | SATURATION_EVENTS, first frame of an episode |
| 8 | DROPPED | frames lost in this stream | frames lost since the last report, capped at 65,535 | EVENT_FRAMES, at most every 100 ms, when the transmit ring dropped a frame or the grid skipped frames after a stall (Section 7) |
| 9 | SATURATION_END | as type 7 | every bit seen during the episode | SATURATION_EVENTS, after 20 frames in a row without a bit |
| 10 | ARM_EXPIRED | SYNC IN edges so far | arm timeout, minutes | EVENT_FRAMES, the arm timed out without an edge; stamp 0 |

### 13.3 Ordering and loss

Sort frames by stamp, never by arrival. An event frame usually arrives before the plate frames of the same moment: plate frames leave about 10 to 15 ms after their stamp (the resampler's latency, Section 4.8), while event frames leave within one main-loop pass of the edge.

Event frames go through the same transmit ring as plate frames. When the ring is full, they are dropped, not waited for. The counters show the gap, and type 8 reports it. Interrupts queue up to 32 events between two main-loop passes; GET_SYNC_MODE reports overflows.

### 13.4 Timing claims and how they are made

All of these are inferred from code; none is measured yet.

- An edge is timed by the cycle counter at the start of its interrupt, so its error is the interrupt latency, a few microseconds while another priority-0 interrupt runs.
- A pulse edge is late by the timer interrupt's latency, which its offset reports.
- The trigger start puts tick 0 within one tick (0.1 ms) before the edge.
- A host that needs better than 0.1 ms uses the offset field, not the stamp alone.

### 13.5 Vectors

To test a decoder, use `python/tests/fixtures/sync_events.json`. It holds event frames of every type and two GET_SYNC_MODE replies, written by the firmware's own encoder. The Python, TypeScript, MATLAB and C++ clients decode every case in their tests (the C++ tests read the same file from `vectors/sync_events.json`).

## 14. Four plates

Some FDTs read four plates. The frame format, the command codes and the timing contract are the same as with two. The plate addresses, the number of placeholders and the highest usable rate differ.

### 14.1 Ask the FDT what it can do

Read features from the FDT itself, not from its version string.

- **Sync jack:** GET_SYNC_MODE 0x29 is answered by firmware with the sync jack and gets NACK 7 from firmware without it ([Host commands](04-host-commands.md), Section 3.9).
- **Number of plates:** count the plate addresses in the stream and in the GET_STATUS reply.

`contracts/firmware-capabilities.v1.json` lists what each firmware version does.

### 14.2 Plate addresses 1 to 4

Firmware with four plates reads plate addresses 1 to 4, each with one or two pads (PLATFORMS_MAX is 4 + 1). Byte 2 of a stream frame is then 1, 2, 3 or 4. The 24-byte layout of Section 2 is unchanged.

The FDT waits for two plates after a power-on and adds a plate with a higher address when it answers, so a two-plate FDT behaves as before. Only plates 1 and 2 drive the analog outputs.

GET_STATUS sends one record per detected platform, so a four-plate FDT answers with five records ([Status, health and versions](06-status-health-versions.md), Section 2.1). The Python and TypeScript clients read that from SDK 0.3.1.

### 14.3 Start-up placeholders

START sends one placeholder frame (Section 6) for each plate slot from 1 up to the highest plate the FDT waits for: plates 1 and 2 on a two-plate FDT, more when a plate with a higher address has answered. Treat every frame with stamp 0 at the start of a stream as a placeholder, whatever its plate address, and do not count plate address 0 as a plate.

### 14.4 Rate with four plates

With four plates, use up to 1,000 frames per second per plate (SET_FILTER 0x1C, [Host commands](04-host-commands.md)). Four plates at 2,000 frames per second need about 192 kB/s, and the 1,500,000 baud host link carries about 150 kB/s. In a test, none were lost at 1,000 and about 22 % were lost at 2,000 (measured). A lost frame shows as a gap in the stamps (Section 7).

### 14.5 Start after a reset, and the watchdog

With four plates, wait at least 8 s for the first frame after START. When START is sent right after a reset, the first frame arrives after about 2.41 s, and a command sent meanwhile is answered in about 364 ms (measured).

If the FDT ever stops responding, its watchdog restarts it within about 8 s. A host sees the stream stop and then the FDT answer again. After the restart the FDT is idle, so send START again. The sync mode is then 0, as after a power-on.

### 14.6 Clipped load cells

With pad 2.9.0.0, a load cell can read twice the force before it clips (reaches the end of its range).

A pad channel within 2 % of the int16 limit sets bit 6 (0x40) in the detail field of the SATURATION event (Section 13, type 7), for pad 2.8 and 2.9 alike. The event comes only in SATURATION_EVENTS mode (SET_SYNC_MODE bit 0x20).
