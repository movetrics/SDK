# 20 The simulator: a virtual FDT for everyone without one

Run a virtual FDT that speaks the real host protocol, so you can build and test a client without hardware.

The command `movetrics-fdt simulate` runs a virtual FDT (Force Data Terminal, the box the force plates connect to). It speaks the real host protocol on a TCP port, a pseudo-terminal (a software stand-in for a serial port, on Linux and macOS) or a serial port. The **host** is the computer or phone that talks to the FDT.

At the byte level the simulator behaves like a real FDT in these ways (what differs is listed under [Not modelled](#not-modelled)). It has the same:

- frame envelope (header and end marker) and CRC checksum;
- placeholder frames with stamp 0 after START;
- 0.1 ms time grid;
- NACK codes (error replies);
- sleep (power saving) and wake.

Use it to build and test anything that talks to an FDT, in CI (automated test runs) and on a laptop. It models what the firmware is documented to do. When a program works on it, the same program runs on a real FDT with one changed line, the transport (the object that opens the connection).

## Run it

Install the package, then start the simulator in one of these ways:

    pip install "movetrics-fdt @ git+https://github.com/movetrics/sdk#subdirectory=python"   # gives the movetrics-fdt command
    movetrics-fdt simulate --tcp 7800              # FDT 1.2.8.20 on 127.0.0.1:7800
    movetrics-fdt simulate --pty /tmp/fdt          # a serial-like device (Linux, macOS); open /tmp/fdt like a COM port
    movetrics-fdt simulate --serial COM11          # a serial port, such as one end of a com0com pair on Windows
    movetrics-fdt simulate --tcp 7800 --plates 4   # four plates instead of two
    movetrics-fdt simulate --tcp 7800 --profile sync --sync-pulse-s 1     # sync modes and a 1 Hz SYNC IN pulse
    movetrics-fdt simulate --tcp 7800 --replay exam-channels.csv          # replay a Studio export, gaps kept

It prints `READY host:port` (or `READY path`, `READY COM11`) when it accepts connections. Connect after you see that line.

Choose which firmware behaviour it follows with `--profile`: `1.2.8.2`, `1.2.8.20` (the default) or `sync`.

### Serial ports on Windows

With `--serial`, your program opens a COM port exactly as it opens an FDT's port, so your serial code runs too. Use a virtual port pair such as com0com, which joins two ports, for example `COM10` and `COM11`:

1. Start the simulator on `COM11`.
2. Open `COM10` in your program.

One virtual FDT serves the port while the simulator runs, so a program that closes and reopens its end finds it as it left it. `--serial` needs pyserial (`pip install "movetrics-fdt[serial] @ git+https://github.com/movetrics/sdk#subdirectory=python"`).

### From Python

Start `movetrics-fdt simulate --tcp 7800`, then run this program. It prints the time, vertical force and centre of pressure of plate 1 for about one second:

```python
import asyncio
from movetrics_fdt import FdtClient, TcpTransport, Sample

async def main():
    async with FdtClient(TcpTransport("127.0.0.1", 7800)) as fdt:
        await fdt.set_rate(2000)
        await fdt.start_stream()
        async for item in fdt.samples():
            if isinstance(item, Sample) and item.plate == 1:
                print(f"{item.t:.4f} s  fz {item.fz:.0f} N  cop_x {item.cop_x * 1000:.1f} mm")
            if item.t > 1:
                break
        await fdt.stop_stream()

asyncio.run(main())
```

## What it models

The column "Profiles" says which `--profile` values the behaviour applies to.

| Behaviour | Profiles | Source |
|---|---|---|
| GET_FW_VERSION string | `1.2.8.2`, `1.2.8.20`, `sync` (reports `1.2.8.24`) | code |
| Default rate after power-up: 500 (1.2.8.2) or 1,000 (1.2.8.5 and later) frames/s per plate | all | code |
| SET_FILTER 0x1C answers ACK. It answers NACK 3 for a cutoff at or above half the rate, or a rate outside 50 to 2,000 | all | code |
| START sends one placeholder per plate with stamp 0, then frames on the grid of 10,000 / rate ticks | all | code, [Measurement stream](05-measurement-stream.md) section 6 |
| STOP answers ACK from address 0xFF | all | code |
| GET_STATUS sends a general record plus one per plate, 86 bytes each, with battery 255 (not measured) | all | code |
| Plates on the chain (`--plates N`, default 2): one START placeholder and one status record per plate, and frames for each plate on the same grid. With three or four plates, a second person of the same weight stands on plates 3 and 4 | all | [Measurement stream](05-measurement-stream.md) section 14 |
| KEEP_ALIVE 0x26 sets the sleep interval and sends no reply. The interval is capped at 300 s on 1.2.8.9 and later | all | code, measured |
| The FDT sleeps after the last command (600 s or 300 s). The first command wakes it. START waits about 4.6 s for the pads (the sensor boards inside the plates) on 1.2.8.10 and later | all | measured on a real FDT (20 Oct) |
| Every other code, including calibration and tare (zeroing), answers NACK 7. If a script tries to write something, the simulator refuses it, so you find out before the script reaches a real FDT | all | by design |
| A request with a payload and a bad CRC answers NACK 9 | all | [Host link framing](03-host-link-framing.md) |
| SET_SYNC_MODE 0x28 and GET_SYNC_MODE 0x29 with their refusals (NACK 3, NACK 8); event frames at address 0xFD code 0x0E with sub-tick offsets; armed start with placeholders and arm timeout; stop on fall; master out; pulse train rising at ticks 1, 1 + P, ...; saturation start and end with the channel mask | `sync` | FDT 1.2.8.24 specification (not yet measured on hardware) |
| Values beyond ±32,767 wrap around (int16) | all | code, [Measurement stream](05-measurement-stream.md) section 3.2 |

Terms in the `sync` row: an **armed start** is a START that waits for a SYNC IN signal before the stream runs. A **sub-tick offset** gives an edge time finer than the 0.1 ms tick. [Measurement stream](05-measurement-stream.md), section 13, describes event frames.

## Signals

Choose what the plates measure:

- `--signal stand` (the default): a standing person who sways.
- `cmj`: a countermovement jump every 6 s.
- `empty`: empty plates.
- Or use `--replay` with a Studio `-channels.csv` file. The simulator converts Studio's signs back to the signs the FDT sends, so the decoded values equal the file's values. Gaps in the file stay gaps unless you add `--fill-gaps`.

## Sync pulses

`--sync-pulse-s S` drives SYNC IN with a 5 ms pulse at every multiple of S seconds on the host clock. Use it with `--profile sync`; only that profile reports each edge as an event frame. Each edge keeps its exact time even when the event loop wakes late (on some Windows systems a 1 ms sleep takes about 15 ms), so no pulse is lost.

## Faults for host tests

Use these options to check how your program handles problems:

- `--drop-every N`: one frame in N is lost.
- `--hold AT FOR`: nothing is sent for FOR s from AT s, as in a USB stall.
- `--clock-ppm P`: the FDT clock runs P ppm (parts per million) fast against the host, for drift and alignment tests.
- `--scale K`: every load is multiplied by K. A value of 20 provokes the int16 wrap.
- `--asleep`: the simulator starts asleep, so the first START waits for the pads.

## In tests

The protocol model `movetrics_fdt.simulator.VirtualFdt` does no input or output itself. You call `feed(bytes, now)` and `advance(now)` with a clock that you pass in, so a test of ten minutes of stream runs in a second. `python/tests/test_simulator.py` shows both styles:

- the model on a fake clock;
- `FdtClient` over TCP to a served instance (2 s at 2,000 frames/s per plate, no frame lost, pulse train events every 0.5 s).

Measured in a container on 28 Oct 2026: `FdtClient` over the pseudo-terminal at 2,000 frames/s per plate, two plates, 2 s: 7,999 samples, none dropped.

## Not modelled

The simulator does not model:

- Bluetooth timing;
- USB latency (delay) and its jitter (frames arrive as fast as the host reads);
- the pads' own sample queue and its stale frames;
- GET_CURRENT_CONFIG and SET_TARE;
- firmware update;
- the analog outputs;
- the clipping of values at the int16 limit on firmware 1.2.8.24 and later (every profile wraps them instead).

If your program depends on one of these, test it on a real FDT.
