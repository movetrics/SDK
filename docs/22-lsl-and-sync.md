# 22 Recording next to EMG, cameras and a second FDT: LSL and sync helpers

Record FDT force data on one time base with EMG, cameras or a second FDT, by publishing it over LSL or by wiring sync pulses.

The FDT's sync modes run in every SDK client and in the simulator, and a real FDT with the sync jack answers the host's question about them (measured). The timing of sync edges on an FDT is not yet measured.

The FDT (Force Data Terminal) is the Movetrics unit that the force plates connect to. The host is the computer or phone that talks to the FDT. The FDT sends the forces as a stream of frames, one frame per plate and sample, and each frame carries a stamp: the sample's time on the FDT's own clock.

Two routes put FDT data on one time base with other devices:

| Route | What you need | What you get |
|---|---|---|
| **LSL** (Lab Streaming Layer, a system that sends time-stamped data streams between programs) | No cable | LabRecorder, LSL's recording program, records the FDT and any LSL device (EMG, EEG, eye tracking, PLUX OpenSignals, Noraxon's LSL bridge) into one XDF file. The data are aligned to within the clock-mapping error described under [LSL from Python](#lsl-from-python), apart from a constant delay |
| **Sync pulses** (electrical pulses on a wire) | A cable to the FDT's SYNC IN (input) or SYNC OUT (output) | Sample-level alignment. The FDT stamps each edge (the moment the signal switches) on the clock that stamps the forces, so edge and forces stay lined up however late the data reach the computer |

The sync pulses use the FDT's sync modes, the settings that say what SYNC IN and SYNC OUT do. A host asks the FDT for them with `get_sync_mode()`.

With NOKOV's XINGYING motion capture software, `movetrics-fdt nokov-record` cuts an FDT file for every XINGYING take (one recording from start to stop). It uses XINGYING's own start and stop messages, mapped onto the FDT clock with the [clock mapping](#clock-mapping-exactly) below. See [chapter 24, Work with NOKOV XINGYING](24-nokov.md).

Three clients publish the same LSL streams:

- Python: `LslBridge`.
- MATLAB: `movetrics.LslBridge`.
- TypeScript, for a web page that reads the FDT in the browser: `LslRelay`, which sends the data through the Python relay.

Whichever client publishes, LabRecorder sees the same stream names, channels, units, description and clock method.

## LSL from Python

The package installs straight from GitHub. The `lsl` extra brings pylsl (the Python LSL library), whose wheel (prebuilt package) includes liblsl, the LSL library itself, for Windows, macOS and Linux:

```sh
pip install "movetrics-fdt[lsl,serial] @ git+https://github.com/movetrics/sdk#subdirectory=python"
```

Then run this script. It connects to the FDT over USB, sets 2,000 frames per second per plate and publishes two plates on LSL until you stop it:

```python
import asyncio
from movetrics_fdt import FdtClient, SerialTransport
from movetrics_fdt.lsl import LslBridge

async def main():
    async with FdtClient(SerialTransport("/dev/tty.usbserial-XXXX")) as fdt:   # COM3 on Windows
        version = await fdt.get_firmware_version()
        await fdt.set_rate(2000)
        bridge = LslBridge(2000, plates=(1, 2), firmware=version.stm32FW)
        await fdt.start_stream()
        async for item in fdt.samples():
            bridge.push(item)          # Ctrl-C to stop; LabRecorder records the streams

asyncio.run(main())
```

The full script is `examples/python/lsl_stream.py`; with `--simulate` it runs against the simulator.

LabRecorder then lists these streams:

| Stream | Type | Rate | Channels |
|---|---|---|---|
| `Movetrics FDT plate 1`, `… plate 2` | Force | FDT rate | `fx fy fz` forces in N, `mx my mz` moments in N·m, `cop_x cop_y` centre of pressure in m. Names, units and signs are those of [chapter 19, Vocabulary, units and frames](19-vocabulary-and-units.md) |
| `Movetrics FDT markers` | Markers | irregular | Event names (`sync_in_rise`, …), `gap plate=P missing=N` for samples that did not arrive, and free text from `mark()` |

**Source ids and labels.** LSL identifies each stream by a source id. The ids are fixed (`movetrics-fdt-plate1`, …), so LabRecorder reconnects after a restart.

With more than one FDT on the network, give each bridge a label. `LslBridge(2000, device="B")` publishes `Movetrics FDT B plate 1`, … with source ids `movetrics-fdt-B-plate1`, …, and writes the label into each plate stream's description. The example script takes `--device B`. The SDK does not read the FDT's serial number, so you choose the label. Without a label, two FDTs publish the same names and ids, and LabRecorder cannot tell them apart. `close()` takes the streams off the network.

**Timing.** The bridge gives each sample an LSL stamp: the FDT stamp mapped onto LSL's clock by a line (offset and drift). The line is fitted through the least-delayed frame of each second, so uneven USB delivery (jitter of up to 16 ms with the FT232R, the FDT's USB serial chip) does not enter the time base.

- Measured in the SDK tests, with simulated arrival jitter of 0 to 16 ms: the stamps are spaced at the FDT's sample period within 0.2 ms after a 3 s warm-up.
- In a longer simulation (50 ppm clock drift, 60 s at 2,000 Hz), the stamps stayed within 0.3 ms of the truth.

The mapping cannot remove the constant part of the delay, because it aligns by arrival times. That constant part is:

- mostly the frame latency, which is 10.4 to 14.5 ms depending on the stream rate ([chapter 05, section 4.8](05-measurement-stream.md));
- plus the shortest USB delay;
- plus, while the FDT's low-pass filter is on, the filter's delay.

`latency_s` subtracts a delay you have measured. A trigger recorded on SYNC IN also removes the constant delay, except for the delays listed under [What a sync edge corrects, and what it cannot](#what-a-sync-edge-corrects-and-what-it-cannot).

**Gaps.** A gap (samples that did not arrive) stays a gap, because LSL carries a stamp with every sample. The bridge also announces each gap on the marker stream.

The bridge is not yet run with a real FDT and LabRecorder. The samples it publishes come from the Python client, which streamed from a real FDT at 2,000 frames per second per plate without a lost sample (measured).

### Clock mapping, exactly

Every client maps the FDT's stamps onto the LSL clock with the method below. `vectors/clock_map.json` holds test vectors that pin the method down pair by pair. Their expected values are computed from this description (`tools/gen_clock_map_vectors.py`), not from a client.

1. Each sample gives a pair of times: its FDT time `device` (the stamp in seconds) and `arrival`, the LSL clock when the host read it. Compute `diff = arrival - device`.
2. Group the pairs into blocks of `block_seconds`, 1 s by default: a pair belongs to block `floor(device / block_seconds)`. In each block, the pair with the smallest `diff` (the first one on a tie) gives the block's point `(device, diff)`. A block closes when the first pair of a later block arrives.
3. Once three blocks have closed, `offset(t) = mean_diff + slope * (t - mean_device)`: the least-squares line through the last `window_blocks` points, 300 by default. Until then, `offset` is the smallest `diff` seen so far, the current pair included, so the first three seconds are a warm-up.
4. A sample's stamp on LSL is `device + offset(device) - latency`, computed right after its pair is taken. `latency` is a measured constant delay, 0 by default.
5. For each stream, drop a sample whose FDT stamp does not rise (count it as `repeated_dropped`). If an LSL stamp would not rise above the previous one, hold it 1 µs above the previous one, because LSL needs rising stamps.

The Python and MATLAB clock maps pass every case in the file, and the relay uses the Python one. A client in another language is correct when it passes these cases too.

## From a web page: the relay

A page that reads the FDT in the browser (`WebSerialTransport`, `WebBluetoothTransport`) cannot publish LSL, because browsers cannot open the sockets LSL uses. The relay is a small program on the same computer that takes the page's samples over a WebSocket and publishes them with `LslBridge`. Only one program can own an FDT's stream, so the relay is also how a browser recorder and LabRecorder share one FDT.

First start the relay:

```sh
pip install "movetrics-fdt[relay] @ git+https://github.com/movetrics/sdk#subdirectory=python"
movetrics-fdt lsl-relay          # prints READY ws://127.0.0.1:7812
```

Then send the samples from the page with `LslRelay`:

```ts
import { FdtClient, LslRelay, WebSerialTransport } from 'movetrics-fdt-sdk';

const client = new FdtClient(await WebSerialTransport.open(await navigator.serial.requestPort()));
const version = await client.getFwVersion();
await client.setRate(2000);
const relay = await LslRelay.open({ rateHz: 2000, plates: [1, 2], firmware: version.stm32FW });
console.log(relay.streams);            // what to tick in LabRecorder
await client.startStream();
for await (const item of client.samples()) relay.push(item);
```

- **Who may connect.** The relay listens on 127.0.0.1 only. It accepts pages served from this computer (`http://localhost:…`, `http://127.0.0.1:…`) and programs that send no Origin header. Any other site must be named: `movetrics-fdt lsl-relay --allow-origin https://lab.example.org`. A page from elsewhere is refused at the handshake (HTTP 403). Only one page can be connected at a time: a second one is closed with code 1013.
- **What the relay checks.** The page first sends a hello message (protocol version 1, rate, plates 1 to 4, firmware, an optional `device` label), then batches of samples, events and gaps. Numbers must be finite. The exception is `cop_x` and `cop_y`, which travel as `null` where the vocabulary has NaN and become NaN again on LSL. A message that the relay cannot accept closes the connection with code 1007 (bad data) or 1008 (refused) and a reason. `LslRelay` raises it as `LslRelayError` and resolves `relay.closed` with it. The protocol is described in `python/movetrics_fdt/relay.py`.
- **Timing.** The relay stamps each message when it arrives and maps the FDT clock onto LSL's from those arrival times, by the [clock mapping](#clock-mapping-exactly) above. `LslRelay` sends within `flushMs` (10 ms), and the least-delayed message of each second still carries the mapping. When the page leaves, the relay takes its streams off the network.
- **Labels.** `device` in `LslRelay.open`, or `--device` on the relay (which wins), names the FDT as in Python.

The relay was run end to end with the simulator (simulated). The TypeScript client in Node read the SDK simulator over TCP for 8 s at 1,000 frames per second per plate and pushed the data through `LslRelay` and the relay to an LSL inlet (a receiver). All 8,000 samples of plate 1 arrived, with rising stamps within 0.07 ms of the 1 ms spacing after the warm-up. The NaN centre of pressure of the flight phase was kept, and the marker was delivered. Not yet run from a browser or with a real FDT.

## From MATLAB

`movetrics.LslBridge` publishes the same streams from the MATLAB toolbox. It needs [liblsl-Matlab](https://github.com/labstreaminglayer/liblsl-Matlab) (MIT licence) on the path.

```matlab
addpath('path/to/liblsl-Matlab');                     % with its bin folder holding the liblsl library
fdt = movetrics.Fdt("COM3"); fdt.setRate(2000, 0);
bridge = movetrics.LslBridge(2000, [1 2], 'Firmware', fdt.firmware);   % 'Device', 'B' for a second FDT
disp(bridge.StreamNames)                              % what to tick in LabRecorder
fdt.start();
while true, bridge.push(fdt.read(0.05)); end          % Ctrl-C stops
```

`push` takes what `fdt.read` returns. All the samples of one read share one arrival time, so keep reads short (50 ms or less): the least-delayed read of each second then sets the clock mapping. The full script is `matlab/examples/lsl_stream.m`. You can also use `movetrics.ClockMap` on its own, and `close()` takes the streams off the network.

Tested in GNU Octave 8.4 with liblsl-Matlab and liblsl 1.18 (simulated): 5 s of two plates, read in 20 ms reads that arrived 3 to 13 ms late, came out on LSL with rising stamps within 0.2 ms of the FDT's 1 ms spacing after the warm-up. The NaN centre of pressure was kept, the markers were delivered, and the clock map passes `vectors/clock_map.json`. The toolbox is written for MATLAB; it is not yet run in MATLAB itself or with a real FDT.

## Next to Noraxon EMG

Noraxon publishes an LSL bridge for its myoRESEARCH (MR) software: [Noraxon-LSL](https://github.com/Noraxon/Noraxon-LSL) (MIT licence, Python). It runs on the MR computer, reads MR's HTTP streaming and publishes one LSL stream per timed MR channel (type `EMG` for EMG channels). It stamps the data from MR's model of the sensor clock. With it, LabRecorder records Noraxon EMG and the FDT into one XDF file:

1. In MR, turn on HTTP streaming and the setting that synchronises the Ultium and PC clocks (Noraxon-LSL creates no streams without it), and start a measurement.
2. On the MR computer, start Noraxon-LSL as its README describes.
3. On the same computer or another one on the network, start an FDT publisher: `python examples/python/lsl_stream.py --port COM3`, the MATLAB bridge or the relay.
4. In LabRecorder, tick the Noraxon streams and `Movetrics FDT plate 1`, `plate 2` and `markers`, and record.

Each device keeps its own clock, and both arrive on the LSL time base: the FDT with its mapped stamps and Noraxon with its sensor-clock stamps. Between computers, LSL's clock synchronisation aligns them. Noraxon-LSL's `Markers` streams carry numbers (MR switch channels), not text. This section follows Noraxon-LSL's code and README as published on 16 Nov 2026 (with MR or Noraxon hardware: not yet measured). Noraxon has not tested or endorsed this combination.

## What a sync edge corrects, and what it cannot

A trigger is a sync pulse that both recordings see. Lining two recordings up on it removes only the delays that happen after the point where the trigger joins the data.

The FDT stamps each frame with the time its forces describe, and each SYNC IN edge with the time it arrived, on the same clock ([chapter 05, sections 4.8 and 13](05-measurement-stream.md); from the code, not yet measured on an FDT). Every delay after that point applies to the edge and the forces alike, so lining up on the edge removes it: the frame latency, USB or Bluetooth delivery and the host's buffering.

Two delays come before that point and stay in the forces:

- **The low-pass filter.** It delays the forces against their stamps by an amount that depends on frequency. For the default 50 Hz second-order Butterworth filter, that is about 4.5 ms for slow changes and up to 5.4 ms around 30 to 40 Hz (computed). No edge can correct it. For millisecond timing, record with the filter off (`set_rate(rate, 0)`) and filter afterwards with a zero-lag filter.
- **The plate's electronics.** A small fixed delay before the samples are taken, the same in every recording. A tap test (striking the plate with a rod that also signals the moment of contact) measures it ([chapter 23, section 23.4](23-analog-outputs.md)).

The LSL clock mapping aligns by arrival times, not by an edge, so it keeps the constant part of the delay (see **Timing** under [LSL from Python](#lsl-from-python)). A trigger recorded on SYNC IN comes out on the marker stream with its FDT time. With any device that records the same trigger, that constant delay drops out too, except for the two delays listed above.

The analog outputs carry no edge today. SYNC OUT copies SYNC IN within microseconds, while the forces leave the outputs about 16 to 19 ms after they happened at Studio's settings ([chapter 23, section 23.4](23-analog-outputs.md)). A trigger therefore marks when an analog recording started, but it leaves the forces of that recording late. Chapter 23 says how to measure that delay, and describes the planned change that sends the trigger out with the analog forces so that the delay cancels.

## Sync helpers (`movetrics_fdt.sync`)

The `movetrics_fdt.sync` module lines up FDT times with other clocks. It offers four helpers:

- `align(fdt_edge_times, other_edge_times)` returns `Alignment(offset_s, drift_ppm, residual_s, pairs, unmatched)`, with `to_other(t)` and `to_fdt(t)` to convert times. Give it the times of the same pulses as seen on the two clocks. It matches pulses even when either side missed some. Tested: with a drift of 30 ppm over 20 minutes and three missed pulses, the drift was found within 1 ppm and the residual was below 0.1 ms (synthetic).
- `merge(fdt_a_items, fdt_b_items)` makes one recording of four plates on the clock of FDT A. FDT A drives SYNC OUT with a pulse train, and FDT B sees it on SYNC IN with event frames on. B's samples move onto A's clock and become plates 3 and 4. Tested on two simulated FDTs, B's clock 40 ppm fast and started 0.25 s earlier: 30 of 30 pulses matched, and the offset was recovered within 1 ms.
- `ClockMap` converts FDT time to host time. The LSL bridge and the relay use it, and you can use it on its own for any host clock.
- `edge_times(items, "sync_in_rise")` returns the times of one kind of event.

**Two FDTs as one, step by step.** Everything in these steps is simulated; with two real FDTs it is not yet measured.

1. Connect a cable from FDT A's SYNC OUT to FDT B's SYNC IN.
2. With both streams stopped, set the sync modes. On A, `set_sync_mode(SyncMode.PULSE_TRAIN | SyncMode.EVENT_FRAMES)`: A sends a pulse every second by default and reports each one as `sync_out_rise`. On B, `set_sync_mode(SyncMode.EVENT_FRAMES)`: B reports each pulse as `sync_in_rise`.
3. Start both streams and record both.
4. Call `merge(a_items, b_items)`. It returns the merged items and the alignment.
5. Check the returned alignment. A residual above half a sample period means the pulses were not seen cleanly.
