---
title: Python in 5 minutes
description: Stream live force data from an FDT, or from the simulator, into Python 3.10+ (USB or Bluetooth) and save it as CSV, C3D or OpenSim .mot. Install, simulate, read, use real hardware.
---

Read live force data from the plates in Python, then save it in the formats your tools read. Everything below runs without an FDT (Force Data Terminal, the box the plates plug into): step 2 starts a simulated one.

**You need:**

- Python 3.10 or later.
- `git`, which `pip` uses to install from GitHub.
- No FDT until step 4.

## 1. Install

```sh
pip install "movetrics-fdt[serial,c3d,lsl] @ git+https://github.com/movetrics/sdk#subdirectory=python"
```

The package installs straight from GitHub. The words in square brackets are extras: `serial` is for the USB cable, `c3d` for C3D files (the motion capture file format), `lsl` for Lab Streaming Layer (which records several devices together).

## 2. Start a simulated FDT

```sh
movetrics-fdt simulate --tcp 7800 --signal cmj
```

**You should see:** `READY 127.0.0.1:7800`. Leave it running and use a second terminal for the next step. It behaves like an FDT with a person doing a countermovement jump (a jump with a quick dip first) every 6 seconds.

## 3. Read one second of data

```python
import asyncio
from movetrics_fdt import FdtClient, TcpTransport, Sample

async def main():
    async with FdtClient(TcpTransport("127.0.0.1", 7800)) as fdt:
        await fdt.set_rate(2000)                  # samples per second per plate
        await fdt.start_stream()
        async for item in fdt.samples():
            if isinstance(item, Sample) and item.plate == 1 and item.stamp % 1000 == 0:
                print(f"t={item.t:.3f} s   fz={item.fz:7.1f} N   cop_x={item.cop_x * 1000:6.1f} mm")
            if getattr(item, "t", 0) >= 1.0:   # a Gap item has no t
                break
        await fdt.stop_stream()

asyncio.run(main())
```

The program connects to the simulator, asks for 2,000 samples per second per plate and starts the stream. It prints plate 1 every 100 ms (the `stamp` counts 0.1 ms, so every 1,000 stamps is 100 ms), and stops after one second.

**You should see:** about ten lines like `t=0.100 s   fz=  377.0 N   cop_x=   7.8 mm`. `fz` is near half of the simulated person's 750 N, because plate 1 carries one foot.

## 4. Use your FDT instead

:::caution
Keep the plates empty when you start the stream: at the first START after the FDT is switched on or reset, it zeroes the plates, and a load on a plate then becomes its zero.
:::

Plug the FDT in with USB-C and change one line: pass a `SerialTransport` to `FdtClient` where the program passes `TcpTransport`.

```python
from movetrics_fdt import SerialTransport
transport = SerialTransport("COM3")                    # Windows; macOS: "/dev/tty.usbserial-XXXX"
```

On Linux the port is usually `/dev/ttyUSB0`. Only one program can talk to an FDT at a time, so close Movetrics Studio and the app first. On a real FDT whose plates are not stamped on a fixed time grid (see [Measurement stream](../../reference/05-measurement-stream/), section 5.2), the `item.stamp % 1000 == 0` test can match rarely. Count samples instead if you see too few lines.

### Over Bluetooth

Install the `ble` extra:

```sh
pip install "movetrics-fdt[ble] @ git+https://github.com/movetrics/sdk#subdirectory=python"
```

Then connect by address. An FDT advertises the name `Movetrics-BLE`, from bridge 1.4.1.3 with four digits of its own after it; `await discover_bridges()` lists the ones in range.

```python
from movetrics_fdt import BleTransport
transport = BleTransport("AA:BB:CC:DD:EE:FF", pair=True)   # pair=True: Linux, or a system that does not ask
```

Newer FDTs (Bluetooth firmware 1.4 and later) talk only to a paired computer. Pair while the FDT's pairing window is open. It opens for 2 minutes at the first switch-on with no paired device, or after one press of the FDT's reset button. Windows and macOS pair when the FDT asks. If another computer streams from the same FDT over its other port (USB or Bluetooth), newer firmware keeps the stream with that computer, and your `start_stream()` says so.

## 5. Save it in the formats your tools read

```python
from movetrics_fdt.writers import Recording, write_csv, write_c3d, write_mot

rec = Recording.from_samples(items, rate_hz=2000)      # items: what samples() gave you
write_csv(rec, "trial.csv")                            # + trial.csv.json with units, gaps and events
write_c3d(rec, "trial.c3d", gaps="split")              # Visual3D, OpenSim, Mokka, ezc3d
write_mot(rec, "trial.mot")                            # OpenSim external loads
```

`items` is the list of everything `fdt.samples()` gave you. The program in step 3 does not keep it, so add `items = []` before the loop and `items.append(item)` as the first line inside the loop.

Studio exports work too: add `from movetrics_fdt import read_studio_csv`, then use `Recording.from_studio(read_studio_csv("exam-channels.csv"))`.

## What you get

Each `Sample` is one plate at one instant:

| Field | Meaning |
|---|---|
| `t` | Time in seconds, from the FDT's own clock |
| `plate` | Which plate |
| `fx fy fz` | Force in N |
| `mx my mz` | Moment in N·m |
| `cop_x cop_y` | Centre of pressure in m. NaN (not a number) when the vertical force is below 50 N |
| `stamp` | The FDT's counter, in 0.1 ms steps |
| `raw` | The six integers as the FDT sent them |

`samples()` also yields an `Event` for each sync edge (a pulse on the FDT's sync input or output), and a `Gap` before the first sample after a hole (missing samples). [Names, units and axes](../../concepts/units-and-axes/) explains each value.

**Tested on:** a real FDT: two plates at 2,000 samples per second each over USB, three runs of 30 s without a lost sample, and 100 to 500 per second per plate over Bluetooth from a Mac (measured, 2 November 2026). Also the simulator and real Studio exports. [Why you can trust it](../../concepts/tested/).

## Where to go next

- [Names, units and axes](../../concepts/units-and-axes/)
- [Record with EMG and cameras](../emg-and-cameras/): Lab Streaming Layer and sync.
- [OpenSim and Pose2Sim](../opensim/): use the saved C3D and `.mot` files.
- [Build without an FDT](../simulator/): more simulator options.
