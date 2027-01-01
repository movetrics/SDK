# movetrics-fdt-sdk

Use this TypeScript client to read live force data from a Movetrics FDT in a web browser or in Node 22.

The FDT (Force Data Terminal) is the box the force plates connect to. The computer or phone that talks to it is the host. This package is the TypeScript client of the [Movetrics SDK](https://github.com/movetrics/sdk):

- In a browser it connects over USB (Web Serial) or over Bluetooth (Web Bluetooth, through the FDT's Bluetooth bridge).
- It gives the same names and units as every other Movetrics client.
- It has no runtime dependencies.

Version 0.5.0, Apache 2.0. Docs: [developers.movetrics.com](https://developers.movetrics.com).

The client is tested against the same byte vectors (input bytes and expected values) as the Python client, which has streamed from a real FDT without a lost sample. The browser transports are unit-tested against fake ports. With a real FDT in a browser they are not yet measured, so check your first session's samples for gaps (missing samples).

## Install and build

```sh
cd ts
npm install        # typescript 5.9.3 and @types/node 22.20.5 (dev only)
npm test           # node:test, runs the .ts sources directly (Node 22.18 or later)
npm run typecheck  # tsc --noEmit, strict, erasableSyntaxOnly
npm run build      # emits dist/ (ES modules and .d.ts), committed with the sources
```

The tests ran on Node 22.22.0. `dist/` holds the built output. Its declaration files import
`./*.js`, because the build rewrites the `.ts` specifiers in `dist/*.d.ts` after `tsc` runs.

To check that the built package imports, run this from `ts/`. It prints the number of exports.

```sh
node -e "import('./dist/index.js').then((m) => console.log(Object.keys(m).length, 'exports'))"
```

## Use

This program connects over USB, reads the version and status, starts the stream and prints each frame. Run it from a button click, because a browser only shows the port picker after a user gesture.

```ts
import { FdtClient, WebSerialTransport } from 'movetrics-fdt-sdk';

const port = await navigator.serial.requestPort(); // from a user gesture
const client = new FdtClient(await WebSerialTransport.open(port));

const version = await client.getFwVersion();   // { stm32FW, esp32FW, ... }
const status = await client.getStatus();       // { general, platforms, lengthClass }
await client.startStream();
setInterval(() => client.keepAlive(600), 30_000); // the Movetrics Android app does the same

for await (const frame of client.frames()) {
  console.log(frame.platformAddress, frame.timeStamp, frame.forceX, frame.momentZ);
}

await client.stopStream();
await client.close();
```

`client.frames()` gives the raw numbers as the FDT sends them. For values in SI units, use `client.samples()` (below).

In Node there is no built-in USB or Bluetooth transport: pass `FdtClient` any object with the `Transport` interface (`src/transport.ts`).

### Bluetooth

`WebBluetoothTransport.open({ notify, write })` takes two Bluetooth characteristics (data channels) of the FDT's bridge: the TX characteristic as `notify` (data from the FDT) and the RX characteristic as `write` (commands to the FDT). The UUIDs are exported as `BLE_SERVICE_UUID`, `BLE_RX_UUID`, `BLE_TX_UUID` and `BLE_STATUS_UUID`, and the beginning of the advertised name as `BLE_DEVICE_NAME` (filter with `namePrefix`). The bridge accepts one client at a time. The page in `../examples/web` shows both USB and Bluetooth.

### Rate, sync modes and SI values

The shared vocabulary is the set of names, units and signs that every Movetrics client uses (in this package since version 0.3.0). Import `SyncMode` from the package to use this example:

```ts
await client.getFwVersion();                 // setRate refuses unless this is Movetrics 1.2.8.0 or later
await client.setRate(500, 50);               // 50 to 2000 frames per second; cutoff 0 (off) or 1 to 255 Hz
await client.setSyncMode(SyncMode.EVENT_FRAMES | SyncMode.START_ON_RISE); // needs firmware with the sync jack
await client.startStream();
for await (const item of client.samples()) {   // Sample, Event or Gap, in SI units and the plate frame
  if (item.kind === 'sample') console.log(item.t, item.plate, item.fz, item.cop_x);
}
```

Rules for these calls:

- Stop the stream before `setRate` or `setSyncMode`. Both refuse while the stream runs (`FdtRefusedError`, code `streaming`).
- `setRate` refuses firmware older than 1.2.8.0 (code `firmware`).
- `setSyncMode` needs firmware with the sync jack, which syncs the FDT with other equipment. A NACK 7 (the FDT's "unknown command" error) means the firmware has no sync modes (code `no_sync_modes`).

Read the stream with one of these methods:

| Method | Gives |
|---|---|
| `samples()` | `Sample`, `Event` and `Gap` items in SI units and the plate frame (the plate's own axes) |
| `items()` | stream frames and event frames, in the order they arrived |
| `frames()` | stream frames only |
| `events()` | event frames only |

Use only one of them per client, because each item goes to one consumer. The names and units come from `vocabulary.v1.json` and are described in `../docs/19-vocabulary-and-units.md`. In the vocabulary, an `Event` has a `source` (the sync input or the plate), and its time is `stamp / 10000 + offsetUs / 1e6`.

### Lab Streaming Layer from a web page

Lab Streaming Layer (LSL) records data streams from several devices on one clock. A browser cannot publish LSL itself, so this package has a relay client (added in version 0.3.3). `LslRelay` sends the samples over a WebSocket to the SDK's relay, a small program on the same computer. Start it with `movetrics-fdt lsl-relay` (part of the Python package). The relay publishes the same streams as the Python and MATLAB LSL bridges ([docs/22](https://github.com/movetrics/sdk/blob/main/docs/22-lsl-and-sync.md)):

```ts
const relay = await LslRelay.open({ rateHz: 2000, plates: [1, 2], firmware: version.stm32FW }); // device: 'B' for a second FDT
console.log(relay.streams);                   // what to tick in LabRecorder
for await (const item of client.samples()) relay.push(item);
relay.close();
```

`LslRelay` uses the global `WebSocket` (browsers, Node 22) or `options.socket`. It sends items in batches, at most `flushMs` (10 ms) apart, and sends a missing centre of pressure (CoP) as `null`. When the relay has closed the connection, it throws `LslRelayError`; `relay.closed` resolves with the relay's code and reason:

- 1013: another page is already streaming,
- 1007: the relay got data it could not accept.

The relay accepts pages served from this computer. To accept other sites, start it with `--allow-origin`.

## Commands

The client sends eight commands and nothing else. A client test checks the frames written in a session against `IMPLEMENTED_CODES`.

In the table, "Address (pa/da)" is the platform address and the pad address in the request. ACK is the FDT's "accepted" reply and NACK its error reply.

| Method | Command | Address (pa/da) | Reply |
| --- | --- | --- | --- |
| `getFwVersion()` | GET_FW_VERSION 0x23 | 00/00 | 38-byte version record |
| `getStatus()` | GET_STATUS 0x22 | 00/00 | general record, then one per detected plate |
| `startStream()` | START_STREAM 0x01 | FF/FF | no reply on success; a NACK within 250 ms makes the call fail |
| `stopStream()` | STOP_STREAM 0x05 | FF/00 | ACK |
| `keepAlive(seconds)` | KEEP_ALIVE 0x26 | 00/00 | none. Seconds from 1 to 65535; 0 is refused |
| `setRate(fps, cutoffHz = 50)` | SET_FILTER 0x1C (Movetrics 1.2.8+ only) | 00/00 | ACK; 100 ms settle after it |
| `setSyncMode(mode, periodMs, widthMs, debounce, armMin)` | SET_SYNC_MODE 0x28 (sync firmware) | 00/00 | ACK. Six payload bytes; 0 = firmware default |
| `getSyncMode()` | GET_SYNC_MODE 0x29 (sync firmware) | 00/00 | 26-byte state; `null` on NACK 7 (no sync modes) |

All other commands are not implemented. `src/commands.ts` (`NOT_IMPLEMENTED`) gives the reason for each:

- Setters and pad writes outside the reviewed set: 0x07, 0x12, 0x14, 0x15, 0x31, 0x34, 0x53, 0x55.
- Tare: 0x1B (SET_TARE). A tare re-zeroes the plates. To zero the plates, use Movetrics Studio or the Movetrics app.
- Flash writes (saving to permanent memory): 0x19 (SAVE_CALIBRATION). Calibration data: 0x52 (PADS_GET_FACTORY_GF).
- Pad health (0x27): its reply layout is in `docs/06-status-health-versions.md` section 7. No test vector covers the reply, so the client does not send the command.
- Firmware update (0x40), FDT reset (0x25), analog test (0x39), debug (0x60 to 0x62).
- Queries outside the first set of features (0x08, 0x13, 0x17, 0x18, 0x1A, 0x24) and codes the firmware does not handle.

Two traps in this firmware:

- Never send 0x25 as a tare. The firmware runs 0x25 as a reset of the FDT.
- A KEEP_ALIVE interval of 0 turns the sleep timer off, so `keepAlive(0)` throws `RangeError`.

## Replies and errors

How the client reads replies:

- It reads each reply by length, command byte and CRC (checksum), not by the end marker `04 04`. A reply that contains `04 04` in its data is therefore not cut short.
- It runs requests one at a time and matches each reply to its request by the command byte.
- A GET_STATUS reply does not say how many records it has. The client reads until the line is quiet for 150 ms, or until 3 s have passed, and then parses the records as one reply.

How calls fail:

| Error | When |
|---|---|
| `FdtNackError` | the FDT sends a NACK; the error carries the code and its name |
| `FdtTimeoutError` | no reply arrives in time |
| `FdtClosedError` | the client or the link is closed |
| `FrameEncodeError` | `encodeHostFrame` refuses to build a request |

`encodeHostFrame` refuses two kinds of request:

- A frame with `04 04` before its end, because the FDT splits incoming bytes at `04 04` and would cut the request short (`docs/03-host-link-framing.md`, section 3.3). The error has `code === 'early_04_04_delimiter'`. Example: GET_STATUS to FF/FF.
- A command in `NOT_IMPLEMENTED`, with `FrameEncodeError` code `not_implemented`. The client never sends one.

Starting the stream:

- START_STREAM has no success reply (`docs/04-host-commands.md`, section 2). The firmware then sends one placeholder frame for each plate, with timeStamp 0. A placeholder is not a measurement. The vectors record stream indexes 0 and 1 as these placeholders (`vectors/README.md`, notes).
- In the first 8 s after the FDT restarts, START first waits for a plate that has not answered yet. The placeholders and the first frames can then arrive seconds late. `timeouts.settle` only waits for a NACK and does not cover this delay.

`frames()` gives the raw numbers as the FDT sends them. `samples()` turns them into SI units and the plate frame ([chapter 19](https://github.com/movetrics/sdk/blob/main/docs/19-vocabulary-and-units.md)).

## Timing limits (client policy)

The firmware sets no time limits for the host. The client chooses these, and you can change them with `new FdtClient(transport, { timeouts, frameBacklog })`.

| Option | Default | Used for |
| --- | --- | --- |
| `timeouts.reply` | 1000 ms | ACK, NACK, version reply, first status record |
| `timeouts.status` | 3000 ms | the whole GET_STATUS reply |
| `timeouts.statusQuiet` | 150 ms | silence that ends a GET_STATUS reply |
| `timeouts.settle` | 250 ms | how long START_STREAM waits for a NACK |
| `frameBacklog` | 4096 frames | stream frames kept for `frames()`; the oldest are dropped and counted in `droppedFrames` |

## Coverage by the vectors

`test/vectors.test.ts` runs the byte-level cases in `../vectors`. Every case is checked, and no anchor (a case taken from a real FDT or a published value) is skipped.

| File | Cases | Checked | Anchors checked |
| --- | ---: | ---: | ---: |
| `crc16.json` | 6 | 6 | 2 |
| `host_frames.json` | 24 | 24 | 9 |
| `stream_frames.json` | 13 | 13 | 6 |
| `status.json` | 6 | 6 | 1 |
| `ota_frames.json` | 4 | 4 | 2 |
| total | 53 | 53 | 20 |

One deliberate difference: an earlier FDT reference parser rejects the 86-byte status record and the three-record reply (`status.json`, `reference_parser: "reject"`). This client accepts them, because the FDT has sent that layout since firmware 1.2.6.5. The vectors test checks both sides of that decision. Both parsers accept the 85-byte record.

## Tests

`npm test` runs 215 tests. They cover:

- the vector cases above,
- the sync jack reference vectors (`../python/tests/fixtures/sync_events.json`): 11 event frames and 2 GET_SYNC_MODE replies, decoded, and the event frames re-encoded byte for byte,
- the event frame, and the set-rate and sync-mode requests,
- the vocabulary: placeholders, signs, CoP, gaps, the learnt sample period, the wrap of the stamp, and `combine`,
- the CRC, host framing, the RX splitter (how the FDT cuts incoming bytes into messages) and the reply scanner, including every chunk boundary in the three-record reply,
- the stream and status layouts,
- the client's request matching, GET_STATUS collection, START settling, the stream backlog and the close paths,
- the two transports, with fake port and characteristics.

No test opens a serial port, scans for BLE devices or contacts hardware.

## Notes from the firmware

- The firmware reads 0x1B with `pa` 0 or FF as all plates, and with 1 or 2 as one plate. This client does not send 0x1B.
- USB serial lines: after opening the port, `WebSerialTransport` clears both the DTR and RTS lines with `port.setSignals`, where the browser allows it. A platform without `setSignals` still opens. If the call rejects, `open` fails and the port is closed. The Movetrics Android app never sets either line. Whether opening the port in a browser resets the FDT has not been checked on hardware.
- Keep-alive: the FDT sleeps when no command arrives within the interval (600 s up to firmware 1.2.8.8, 300 s from 1.2.8.9, see [the firmware capability table](https://github.com/movetrics/sdk/blob/main/COMPATIBILITY.md)). It does not sleep while it streams. Call `keepAlive` on a timer while a session is open.
- The layouts of the status and version replies are in [chapter 06](https://github.com/movetrics/sdk/blob/main/docs/06-status-health-versions.md), sections 6 and 7.

## Layout

- `src/bytes.ts`, `src/crc.ts`: byte helpers and CRC-16/CCITT-FALSE.
- `src/frames.ts`: the request encoder, the FDT's RX splitter, the host parser, and the reply
  scanner.
- `src/commands.ts`: command codes, safety classes, the table of commands the firmware handles, NACK names.
- `src/stream.ts`, `src/status.ts`: the 24-byte stream frame, the status records, the version reply.
- `src/client.ts`: `FdtClient`.
- `src/transport.ts`: the `Transport` interface and `AsyncQueue`.
- `src/webserial.ts`, `src/webbluetooth.ts`: the browser transports, written against structural
  interfaces so the package has no DOM or Node types.
- `src/lslrelay.ts`: `LslRelay`, the client of the SDK's Lab Streaming Layer relay.
- `src/errors.ts`, `src/index.ts`.
- `test/`: `*.test.ts` files, a fake transport and fakes for browser objects (`support.ts`), and a
  loader for `../vectors` (`vectors-data.ts`).

## Documents

- [Transports](https://github.com/movetrics/sdk/blob/main/docs/02-transports.md): the USB and Bluetooth links.
- [Host link framing](https://github.com/movetrics/sdk/blob/main/docs/03-host-link-framing.md): frame layouts, CRC, and the `04 04` hazard.
- [Host commands](https://github.com/movetrics/sdk/blob/main/docs/04-host-commands.md): the command table, reply rules and worked frames.
- [Vocabulary and units](https://github.com/movetrics/sdk/blob/main/docs/19-vocabulary-and-units.md): names, units, signs and the centre of pressure.
