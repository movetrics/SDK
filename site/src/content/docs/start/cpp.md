---
title: C++ in 5 minutes
description: Read live force, moment and centre of pressure data from an FDT, or from the simulator, in a C++17 program on Windows, Linux or macOS. Build, run the sample program, write your own code.
---

Get live force data from your plates into a C++ program on Windows, Linux or macOS. The C++ client is one small library with no dependencies. It contains the USB serial link to the FDT (Force Data Terminal, the box the plates plug into), a TCP link for the simulator, and a client that hands you each plate's forces, moments and centre of pressure in SI units (newtons, newton-metres, metres).

**You need:**

- CMake 3.16 or later.
- A C++17 compiler (Visual Studio 2022, MinGW-w64, GCC or Clang).
- `git`, to download the SDK.
- Python 3.10 or later, only for the simulator.
- No FDT. Step 2 starts a simulated one.

## 1. Build the library and the sample program

```sh
git clone https://github.com/movetrics/sdk
cmake -S sdk/cpp -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --config Release
```

**You should see:** the build finishes without errors and produces the library and the sample program `fdt_sample_client`.

## 2. Start a simulated FDT

No FDT on your desk? The SDK's simulator answers like one:

```sh
pip install "movetrics-fdt[serial] @ git+https://github.com/movetrics/sdk#subdirectory=python"
movetrics-fdt simulate --tcp 7800 --signal cmj
```

**You should see:** `READY 127.0.0.1:7800`. Leave it running and open a second terminal for the next step.

## 3. Run the sample program

```sh
build/fdt_sample_client tcp:127.0.0.1:7800 --rate 1000 --seconds 5
```

(With Visual Studio the program is in `build/Release/`.)

**You should see:** the firmware version, the plates the FDT found, then each plate's latest forces, moments and centre of pressure twice a second. When the program stops, it prints a summary: samples per plate, gaps (stretches of missing samples) and events.

## 4. Your own code

```cpp
#include "movetrics/fdt_client.hpp"
#include <cstdio>
namespace fdt = movetrics::fdt;

int main() {
    fdt::Client client(fdt::open_link("tcp:127.0.0.1:7800"));   // the FDT: "COM3", "/dev/ttyUSB0"
    client.set_rate(1000, 0);                                      // frames per second per plate, low-pass off
    client.start_stream();
    for (bool done = false; !done;) {
        for (const fdt::Item& item : client.poll(20)) {          // Sample, Event or Gap, in arrival order
            const auto* s = std::get_if<fdt::Sample>(&item);
            if (s == nullptr || s->plate != 1) continue;
            if (s->stamp % 1000 == 0)                              // every 100 ms (stamps count 0.1 ms)
                std::printf("t=%.3f s  Fz=%.1f N  CoP x=%.1f mm\n", s->t, s->fz, s->cop_x * 1000);
            done = s->t >= 1.0;
        }
    }
    client.stop_stream();
}
```

This program connects to the simulator, sets 1,000 samples per second per plate with the low-pass filter off, streams for one second and prints plate 1 every 100 ms. The `stamp` is the FDT's own counter in steps of 0.1 ms, so `s->stamp % 1000 == 0` is true once every 100 ms on the simulator. On a real FDT whose plates are not stamped on a fixed time grid (see [Measurement stream](../../reference/05-measurement-stream/), section 5.2), that test can match rarely. Count samples instead if you see too few lines.

In CMake: `add_subdirectory(sdk/cpp movetrics_fdt)` and `target_link_libraries(your_app PRIVATE movetrics::fdt)`.

## 5. Use your FDT instead

:::caution
Keep the plates empty when you start the stream: at the first START after the FDT is switched on or reset, it zeroes the plates, and a load on a plate then becomes its zero.
:::

Plug the FDT in with USB-C and give its port instead of `tcp:...`: `COM3` on Windows, `/dev/ttyUSB0` on Linux,
`/dev/cu.usbserial-XXXX` on macOS. The client opens it at 1,500,000 baud, 8N1 (8 data bits, no parity, 1 stop bit), no flow control. Close Movetrics Studio and the app first: only one program can talk to an FDT at a time.

To test your program's serial path without hardware on Windows, connect a virtual COM pair (two software serial ports joined together, for example com0com with `COM10` and `COM11`), start the simulator on one end and open the other:

```sh
movetrics-fdt simulate --serial COM11 --plates 4
build\Release\fdt_sample_client COM10 --rate 1000
```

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

`poll()` also returns an `Event` for each sync edge (a pulse on the FDT's sync input or output), and a `Gap` before the first sample after a hole (missing samples). Use one client from one thread and call `poll()` every few milliseconds to keep up with the stream. [Names, units and axes](../../concepts/units-and-axes/) explains each value.

The client, the sample program and a sketch of how FDT samples map to a motion capture program's force plate channels are in [`cpp/`](https://github.com/movetrics/sdk/tree/main/cpp); its README lists every call.

**Tested on:** the shared byte vectors (test inputs with their exact expected outputs) that every Movetrics client passes, a scripted FDT, and the simulator end to end over TCP and a pseudo-terminal, with two and four plates (simulated); built with GCC, Clang, MinGW-w64, Visual Studio 2022 and Apple Clang. Not yet run against a real FDT; it sends the same bytes as the Python client, which was. [Why you can trust it](../../concepts/tested/).

## Where to go next

- [Names, units and axes](../../concepts/units-and-axes/)
- [Time, gaps and sync](../../concepts/time-and-sync/)
- [Build without an FDT](../simulator/): more simulator options.
