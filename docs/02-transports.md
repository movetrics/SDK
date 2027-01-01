# 02. Transports: how a host reaches the FDT

Connect your software to the FDT over USB or Bluetooth LE: port settings, open and connect steps, throughput, platform notes and pairing.

Public edition of the SDK specification. Statements are marked code (read in the firmware), measured (seen on a device), vector (covered by the test vectors) or simulated (produced by a host test or by the simulator, not by a device).

This chapter describes FDT firmware 1.2.8.0 and bridge firmware 1.3.1.0. A statement about later firmware or a later bridge names its version. The FDT's host port code is the same as in firmware 1.2.6.5. Statements without a mark are read from the firmware's code. Facts that no source shows are marked not yet measured.

The FDT (Force Data Terminal) is the unit that the force plates connect to. The host is the computer or phone that talks to the FDT. Every host reaches the FDT over one of two links, and each link carries a plain stream of bytes:

- **USB:** an FTDI FT232R (a USB-to-serial chip) in the FDT, wired to the FDT's serial port USART3.
- **Bluetooth LE (BLE):** a Bluetooth bridge in the FDT, built on an ESP32-S3 chip and wired to the FDT's serial port UART4.

Both serial ports run at 1,500,000 baud by default, with 8 data bits, no parity, one stop bit (8N1) and no flow control (code).

The FDT treats the two ports alike, with two exceptions a client must know:

1. A reply goes to the port of the last accepted command. The stream (the measurement frames that the FDT sends continuously after START) also follows that port on firmware before 1.2.8.28. From 1.2.8.28 the stream stays with the port that started it (section 2.3).
2. SET_SERIAL_PARAM, the command that changes a serial setting, does not check which port it came from (section 2.3).

The bridge is a transparent byte relay: it passes bytes on without changing them. It forwards bytes only while one phone or computer is subscribed to its notify characteristic (the BLE channel that carries the FDT's output). At other times it discards the FDT's output.

For a new BLE client, follow the connect sequence in section 2.6. A phone client that is known to work uses it. Browser transports (Web Serial and Web Bluetooth) are in section 2.11.

This chapter does not describe the bytes inside a message. The frame layout is in [Host link framing](03-host-link-framing.md).

## 2.1 The transports at a glance

| Transport | Path to the FDT | Host settings | FDT port | Status | Evidence |
|---|---|---|---|---|---|
| USB | USB-C, FTDI FT232R (VID 0x0403, PID 0x6001) | 1,500,000 baud by default, 8N1, no flow control | USART3 | Measured with the SDK's Python client on macOS: two plates at 2,000 frames per second, no lost frame. Works on Windows (reported) and in a phone client (section 2.10). | code, measured |
| BLE | Phone over BLE to the ESP32-S3 bridge, advertised as `Movetrics-BLE`, then UART4 | Nordic UART service (a common BLE service that carries serial data); bridge side 1,500,000 baud, 8N1; commands written with response | UART4 | Measured with the SDK's Python client on a Mac (100 to 500 frames per second per plate) and with a paired Android tablet (sections 2.9 and 2.12). | code, measured |
| Browser | Web Serial (USB) or Web Bluetooth (BLE) | As for USB and BLE | Same ports | Implemented in the TypeScript client and unit-tested; with a real FDT not yet measured (section 2.11). | code |

## 2.2 The FDT's two host ports

Evidence: code.

The FDT sets up both host ports once, at start-up. Both ports use 8 data bits, one stop bit, no parity and no hardware flow control.

The two ports take their baud rate from different places:

- **UART4 (BLE)** always uses 1,500,000.
- **USART3 (USB)** takes its rate from a value in RAM, called the USB baud rate here. The value starts at 1,500,000. At boot, a saved value replaces it if one has been saved.

### Changing the USB baud rate (avoid this)

Do not send SET_SERIAL_PARAM with destination 0. It can lock a USB client out of the FDT, as follows.

1. SET_SERIAL_PARAM (0x31) with destination 0 sets only the value in RAM. It does not reconfigure USART3. USART3 is set up once at start-up, so the running rate changes only at the next boot.
2. Any write of the configuration to flash memory (the FDT's permanent storage) stores the current RAM value. Two commands make that write:
   - 0x19 (SAVE_CALIBRATION) saves without a restart.
   - 0x25 (CONTROLLER_RESET) with destination 0 saves and then restarts the FDT.
3. Every later boot uses the saved value.

A power cycle discards a value that no flash write has stored. A later save of any kind stores the value in RAM, so an earlier rate change then becomes permanent at that save.

No selector (the rate code that SET_SERIAL_PARAM takes) restores 1,500,000. The rate table has six entries: 115,200, 230,400, 460,800, 1,000,000, 2,000,000 and 4,000,000. None of them is 1,500,000.

A client that opens USB at a fixed 1,500,000 baud cannot reach the FDT once a different USB rate is saved. No command restores 1,500,000, and no recovery procedure is known (not yet measured). BLE is not affected, because UART4 always uses the default rate.

### Reading the rate from the status reply

GET_STATUS, the status query, reports the port's settings in a text field called the serial string, in the form `<rate>,8,n,1`:

- On UART4 the string always carries 1,500,000.
- On USART3 it carries the value in RAM. That value can differ from the running rate until the next boot.

A client must not take the USB rate from this string alone.

## 2.3 Which port a reply and the stream use

Evidence: code, and a host test of the FDT's own transport code (vector-level behaviour, simulated).

**Rule for clients:** do not hold a second link open while another one streams.

The FDT takes the oldest command from its command queue, records the port it arrived on, and parses it. If the FDT does not accept the command, it goes back to the previous port. A bad command therefore gets its NACK (error reply) on its own port and leaves the stream where it was.

The transport test checks this. A request with a bad CRC (checksum) on the USB port gets its NACK on USB while the stream stays on BLE. A truncated KEEP_ALIVE is handled the same way.

An accepted command moves the replies to its own port. What happens to the stream depends on the firmware version:

| FDT firmware | Where the stream goes | What a second client on the other port can do |
|---|---|---|
| Up to 1.2.8.27 | To the port of the last accepted command. Every transmit uses the active port at the moment the message is queued, so the stream follows whichever port sent the last accepted command, until the next one arrives. | Its accepted command takes the samples and the replies away from the first client. |
| 1.2.8.28 and later | It stays with the port that started it, until that client stops it ([Measurement stream](05-measurement-stream.md), section 4.5). | While a stream runs, it can ask seven questions. It gets NACK 8 for anything else, START and STOP included. |

The seven questions are GET_SAMPLING_RATE, GET_CHANNEL_MASK, GET_STATUS, GET_FW_VERSION, GET_SERIAL_NUMBER, GET_PAD_HEALTH and GET_SYNC_MODE.

SET_SERIAL_PARAM has no source-port check. A command that arrives on UART4 (over BLE) can therefore set the USB rate, under the save and boot rules in section 2.2.

## 2.4 USB: the FTDI port and a working open sequence

Evidence: code (a phone client).

The steps below are a recipe that is known to work in that phone client. The FDT itself does not require them.

1. Accept the device only if its USB vendor ID (VID) is 0x0403 and its product ID (PID) is 0x6001.
2. Open the device through the platform's USB manager. Fail if no connection is returned.
3. Open the FTDI port so that the DTR and RTS control lines are left alone. The stock open function of the common FTDI library toggles them. Instead:
   - Claim interface 0.
   - Require at least two endpoints. Read from endpoint 0 and write to endpoint 1.
   - Send one vendor control transfer for the FTDI reset.

   The claim that the stock open toggles DTR and RTS comes from a code comment and is not yet measured.
4. Set 1,500,000 baud, 8 data bits, one stop bit and no parity, then no flow control. If any step fails, close the port and raise the error again.
5. Use read buffers of at least 16,384 bytes and a read timeout of 1 to 1,000 ms. Let writes time out after 1,200 ms.

A minimal client needs only five request frames: KEEP_ALIVE (the sleep timer) with 600 s, START, STOP, GET_STATUS and a broadcast SET_TARE (0x1B), which zeroes all plates at once. The SDK clients do not send SET_TARE; with them, zeroing is done in Movetrics Studio or the Movetrics app. [Host link framing](03-host-link-framing.md) gives their bytes and CRC values.

## 2.5 BLE: the bridge

Evidence: code.

The bridge is an ESP32-S3 running NimBLE, a Bluetooth LE software stack. It relays bytes between one BLE client and the FDT's UART4 without changing them.

A BLE device offers its functions as a service that holds characteristics, each identified by a UUID. The bridge offers these:

| Item | UUID or value | Properties | Evidence |
|---|---|---|---|
| Service (advertised) | `6e400001-b5a3-f393-e0a9-e50e24dcca9e` | advertised with the device name | code |
| RX, commands to the FDT | `6e400002-b5a3-f393-e0a9-e50e24dcca9e` | write with response | code |
| TX, the FDT's output to the phone | `6e400003-b5a3-f393-e0a9-e50e24dcca9e` | notify | code |
| Status, read-only text | `52e528e4-f391-4f88-a43a-3d911f82e040` | read, up to 244 bytes | code |
| Device name | `Movetrics-BLE`; from bridge 1.4.1.3 with the last four digits of its Bluetooth address, `Movetrics-BLE 82F5` | look for the service, or for a name that begins with `Movetrics-BLE` | code |

Bridge 1.4 and later also require pairing, and their status text is longer (section 2.12).

### How the bridge behaves

**Connection**

- The bridge serves one client. It refuses a second connection at once.
- The bridge asks the phone for a short connection interval (the time between radio exchanges), a latency of 0 (no skipped exchanges) and a longer supervision timeout (how long a silent link lasts before it counts as lost). It also asks for a 251-byte data length and the 2M PHY (the faster radio mode). The phone decides what it grants.

**Commands, from the phone to the FDT**

- The bridge accepts commands only after the phone subscribes to TX. A write before that sets fault 1 and is discarded.
- Removing the subscription during a session also sets fault 1.
- Once a fault is set, the bridge refuses further writes. It disconnects the phone and retries the disconnect every 500 ms. A new connection clears the fault.
- Command bytes leave the bridge's command buffer only as fast as the serial port (UART) accepts them.

**Output, from the FDT to the phone**

- The bridge forwards the FDT's output only while a phone is connected, subscribed and free of faults. It counts all other bytes as discarded. When a session starts, it empties its UART input first.
- One notification carries at most the MTU (the largest BLE packet the link agreed on) minus 3 bytes, and at most 244 bytes. The bridge sends a notification when a full packet is waiting, or 3 ms after the last send.
- Notifications wait while the pool of free buffers in NimBLE is nearly empty, so that incoming writes such as STOP can still be accepted.

**Buffers**

- 4,096 bytes for commands, 32,768 bytes for data going to the phone, and a 16,384-byte UART receive buffer.

**End of a session**

- When a session that sent commands ends, the bridge writes the STOP frame to the FDT. A phone that only connected does not stop a stream started over USB. Measured on 2 November 2026 (bridge 1.3.1.0, FDT 1.2.8.24): a link dropped mid-stream without STOP left the stream stopped.

### Fault codes

The bridge sets these fault codes:

| Code | Name | Set when | Evidence |
|---|---|---|---|
| 1 | NOT_SUBSCRIBED | a write arrives before subscription, or the subscription ends during a session | code |
| 2 | COMMAND_OVERFLOW | the command buffer is full, or a write for a firmware update over the air (OTA) does not fit | code |
| 3 | DATA_OVERFLOW | the 32,768-byte buffer to the phone is full | code |
| 4 | UART_RX_ERROR | the UART reports a receive error during a session | code |
| 5 | BLE_STALLED | a notification is refused for 2,000 ms | code |
| 6 | NOTIFICATION_ERROR | the BLE stack reports a notify error other than a queue-full code | code |

### The status line

The status characteristic holds one line of text. It lists v, fw, mode, sub, mtu, lastFault, the byte counters, ota and trial. `lastFault` holds a fault code from the table above, or from section 2.12. A client should keep the raw line. The reference phone client reads `mode=UART` from it and does not decode the fault codes.

## 2.6 BLE: a working connect sequence

Evidence: code (a phone client that is known to work).

GATT is the part of Bluetooth LE through which a client finds, reads and writes characteristics.

1. Resolve the bridge's address on the phone's Bluetooth adapter. Start a handler thread for the link.
2. Connect with autoConnect off, transport LE and the 1M PHY mask (the standard radio mode). Wait up to 20 s for the link to be ready. On a timeout or failure, close the transport.
3. On a successful connection, request an MTU of 247.
4. On the MTU callback, request high connection priority and the 2M PHY, record the link parameters, and start service discovery. The first two are requests that the phone may refuse. Keep the outcome.
5. Check that service discovery found the RX, TX and status characteristics. If one is missing, the device is not a Movetrics bridge: fail.
6. Enable notifications on TX, and write the notify value to TX's client characteristic configuration descriptor (the setting on the bridge that turns notifications on).
7. When the descriptor write succeeds, mark the link as subscribed and read the status characteristic.
8. Check that the status line contains `mode=UART`. If it does not, the connection fails. Do not check the version string, because an older bridge build reports `v=1.0`.
9. Release the ready signal. Refuse commands until the link is subscribed.

Bridge 1.4 and later serve only a paired host, so pair the host before step 6 (section 2.12).

## 2.7 BLE: writes, retries and reads on the phone

Evidence: code (a phone client that is known to work).

**Writing commands**

- Send each command as a write-with-response to the RX characteristic, one at a time under a lock.
- Wait up to 2,000 ms for the write callback of each write.

**Retrying**

- Never retry START.
- A new client should retry only STOP and KEEP_ALIVE. Retry them every 100 ms for up to 3,000 ms when the bridge rejects the write or the phone's Bluetooth stack reports it busy. The reason is a full notification queue in the bridge.
- Hazard: do not copy the reference client's retry rule. It retries every command except START, so it also retries GET_STATUS and a broadcast SET_TARE, and it retries a write whose callback does not arrive within 2,000 ms. A tare can then run twice if the first write was delivered. This has not been run on hardware.

**Receiving**

- Put incoming notifications into a queue of 2,048 chunks. If the queue is full, fail the link with "receive queue overflow". The queue must not drop data silently.
- A read returns zero bytes on timeout. It reports end of stream once the transport has failed or been closed.
- One read can return any piece of the byte stream, depending on how the notifications arrive. The frame decoder joins the pieces. The decoded content is the same as over USB.

**Closing**

- To close, disconnect, close the GATT handle and stop the handler thread.

## 2.8 The FDT's transmit path, and what a host can see

Evidence: code.

This section explains where the FDT can lose data that it sends or receives, and how a host notices.

- Each host port has its own transmit ring (a circular send buffer) of 4,096 bytes. DMA, the hardware that copies memory to the port, empties the rings, at most 1,024 bytes per transfer. At 1.5 Mbaud, 4,096 bytes take about 27 ms to send.
- A stream frame is dropped at once when its ring is full. A reply waits up to 50 ms for room and is dropped after that.
- The FDT counts these drops, but no command reports the count. The count can be seen only with a debugger. The same holds for the counter of commands that found the command queue full. **A host sees a lost stream frame only as a gap in the frame timestamps.**
- If a DMA transfer fails, the FDT drops the bytes of that transfer, which frees the transmitter for the next one.
- Each port collects its incoming bytes separately, with its own receive assembler and its own DMA cursor (read position). Commands from both ports go into one queue of 16 slots, and the FDT's main loop parses them. A command that finds the queue full is dropped and counted.

## 2.9 Throughput: measured figures

Evidence: measured.

**Use USB above 500 frames per second per plate.** A desktop host can stream over Bluetooth at up to 500 frames per second per plate.

The figures come from the SDK's Python client on an M1 MacBook Pro, with FDT 1.2.8.24, bridge 1.3.1.0 and two plates, on 2 November 2026:

- At 100, 200 and 500 frames per second per plate, the stream was complete over 10 s at each rate.
- At 1,000 frames per second per plate, the Mac's Bluetooth link dropped within about a second.

An earlier Bluetooth record was made on older firmware:

- A Mac, as the BLE central (the side that opens the connection), carried about 15 kB/s of a 25 kB/s stream. The bridge's 32 KB buffer filled and discarded data.
- An Android phone carried the same stream with no loss: 85,453 frames per plate in 171 s. That is about 500 frames per second per plate.
- For comparison, two plates at that rate with 24 bytes per frame give about 24 kB/s, close to the 25 kB/s of the record.

Throughput depends on the host's Bluetooth stack more than on the FDT: the same bridge carried a stream that one Mac could not.

## 2.10 Platform notes

| Platform | What is known | Status | Evidence |
|---|---|---|---|
| Windows | A connection at 1,500,000 baud, 8N1, no flow control is reported to work with the earlier Python reference package. That package lists FTDI candidates by VID 0x0403 without opening them. VID alone is not proof of an FDT. | Reported. With the SDK's own Python client: not yet measured. | measured |
| macOS | The SDK's Python client over USB (firmware 1.2.8.24, two plates): three runs of 30 s at 2,000 frames per second per plate, exactly 2,000 per second and no gap. Opening the port with DTR and RTS cleared does not reset the FDT. For Bluetooth, see section 2.9. | Measured, 2 November 2026. | measured |
| Linux | The Python client opens the USB port through the pyserial library, as on macOS. Bluetooth pairing goes through BlueZ, the Linux Bluetooth stack (section 2.12). | Not yet measured. | code |
| Android USB | Implemented (section 2.4). | Implemented in a phone client. | code |
| Android BLE | Implemented (sections 2.6 and 2.7). | Implemented in a phone client. The acceptance record names older builds. | code |

## 2.11 Browser transports

A web page can reach the FDT through the browser's Web Serial (USB) or Web Bluetooth (BLE) interfaces. The TypeScript client implements both: `WebSerialTransport` (USB) and `WebBluetoothTransport` (the bridge). Both are unit-tested against fake ports.

A first run with a real FDT has to show the following points. None of them is measured yet:

- Whether the browser's serial API opens an FT232R at 1,500,000 baud.
- Whether the browser delivers Bluetooth notifications with the bridge's ordering and its 244-byte packets intact.
- Whether a page can run while a phone client is connected. The bridge accepts one client, so it cannot.
- Which rules for user gestures and secure origins apply to the browser's device picker. These are general browser rules.

## 2.12 BLE: pairing (bridge 1.4 and later)

Bridge 1.4 and later serve only a paired host. This starts with bridge 1.4.0.0, and bridge 1.4.1 and later add the reset-button rules below. Pairing here means bonding: the host and the bridge store a shared key.

A host built for bridge 1.3 needs one change: it must be paired (bonded) before it subscribes or writes. Everything else in sections 2.5 to 2.7 still holds.

### Which bridge version to use

Use bridge 1.4.1.1 or later, not 1.4.1.0.

Bridge 1.4.1.0 answers every write of a paired host to RX and to the update characteristics (used for firmware updates) with ATT error 0x05 (Insufficient Authentication). The host therefore looks unpaired: it cannot send commands and cannot confirm a bridge update. Reading the status and subscribing still work. Pairing again does not help. From SDK 0.3.3, the Python client says so when the status line reads `fw=1.4.1.0`.

### Pairing

- The bridge offers bonding with LE Secure Connections. The default method is "Just Works", which needs no code entry, because the FDT has no display or keys.
- Bridges 1.4.0.0 and 1.4.1.0 refuse legacy pairing, so a host with Bluetooth 4.0 or 4.1 cannot pair with them.
- From bridge 1.4.1.1, only a build with a fixed passkey insists on Secure Connections. A host limited to legacy pairing can therefore bond, inside the pairing window only.
- RX and the update characteristics need an encrypted link. An unpaired write gets "Insufficient Authentication", and the stream goes only to a bonded link.
- The status characteristic stays readable without pairing. It carries no stream data.

### The pairing window

A new host can bond only while the pairing window is open. The window stays open for 2 minutes, and the first new bond closes it.

| Bridge | The window opens |
|---|---|
| 1.4.0.0 | After every switch-on, and after a paired session writes `P` to the update control characteristic. |
| 1.4.1 and later (the reset-button rules) | At switch-on only while no device is paired (first setup); after one press of the FDT's reset button (needs FDT 1.2.8.32 or later); and after a paired session writes `P`. |

Under the reset-button rules, two presses within 10 s are meant to forget every paired device and open the window. A host cannot make the bridge forget its devices: the bridge refuses `F` from a host.

On one FDT (FDT 1.2.8.32, bridge 1.4.1.1), one press opened the window, and two presses opened it without forgetting the paired devices (measured). Until forgetting works, the bridge keeps at most three paired devices and drops the oldest when a new one pairs.

After the bridge has forgotten its devices, remove "Movetrics-BLE" from the host's Bluetooth settings before you pair again. The host still holds its half of the old bond.

### What each host does

| Host | How it pairs |
|---|---|
| Android, macOS, iOS, and Chrome or Edge (Web Bluetooth) | By itself, when the first operation that needs encryption asks for it. Android shows its pairing dialog. |
| Windows | If the host does not prompt, pair once in Settings > Bluetooth while the window is open, or call the platform's pair function (in the Python library bleak: `BleakClient.pair()`). |
| Linux (BlueZ) | Pair with `bluetoothctl` or with bleak's `pair()`. The SDK's Python client does that with `BleTransport(address, pair=True)`. |

### What the bridge does at the start of a link

A bonded host encrypts the link by itself right after it connects. The host needs no change for either of the behaviours below.

- **Up to bridge 1.4.1.1,** the bridge also sends a security request at once, and asks for connection parameters, data length and 2M PHY. With 1.4.1.1, one Android 15 phone paired but could not reconnect (the link timed out, error 0x08, after 5 to 7 s), because these requests overlapped the phone's own encryption.
- **From bridge 1.4.1.2,** the bridge starts nothing at the moment of connection. It sends a security request only to a link that is still unencrypted after 1 s (a host pairing for the first time). The three link requests follow once the link has access, 400 ms apart.

### Dropped links

A link has access once the bridge accepts it as paired and encrypted. The bridge drops a link without access:

- 8 s after connecting outside the pairing window (4 s from bridge 1.4.1.0);
- 30 s after connecting inside the window;
- at once when pairing or encryption fails. `lastFault` then holds fault 7, NOT_AUTHORISED.

The bridge still has only one connection, so while a paired host streams, nobody else can connect.

### Other changes in bridge 1.4

- **STOP at session end.** The bridge writes STOP only when the session's last stream command was START. A host that only asked questions no longer stops a stream that another host started.
- **MTU.** The bridge asks for MTU 247 itself when the host has not, so a host that never asks still gets full notifications.

### The longer status line

From bridge 1.4 the status line adds these fields:

- `acc`: access of this link (0 pending, 1 granted, 2 refused);
- `enc` and `bond`;
- `pair`: seconds left in the pairing window;
- `bonds`;
- `grant` and `refuse`: links since switch-on;
- `pin`: 1 means a build with a fixed passkey.

From bridge 1.4.1.0, `pair`, `bonds` and `btn` go only to a link with access.

The line can be up to 320 characters, so read it with a long read (a read that returns more than one packet). Every field is `key=value`, and a missing key means unknown. A host recognises a bridge that requires pairing by `v=1.4` or later, or by the presence of `acc`.

### Bytes that are not a frame

For about 10 s after a press of the reset button, a host that is connected then can receive up to three bursts of 8 bytes between the FDT's replies. Each burst holds a NUL byte from the line break, then `M` `B`, the operation, a 16-bit nonce (a number used once) and a CRC-16.

A decoder that finds frames by header, length, end marker and CRC skips these bursts, as the SDK's decoders do (tested over every nonce, including the ones that put BE EF inside a burst). The press also restarts the FDT, so a stream running at that moment ends anyway.

### How this section is known

Evidence: code and simulated (the bridge's tests run its program against stand-ins for the Bluetooth stack). Measured on one FDT with bridge 1.4.1.1: a paired Android tablet reconnected ten times with access in 0.5 to 1.0 s and no dialog and streamed for 40 s; a computer that never paired was refused and dropped; one press of the reset button opened the window. Bridge 1.4.1.2's link start is not yet measured.
