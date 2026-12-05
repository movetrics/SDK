---
title: C++ in 5 minutes
description: Live force data from an FDT, or from the simulator, in a C++ program on Windows, Linux or macOS.
---

The C++ client is one small library with no dependencies: the FDT's USB serial link on Windows, Linux and macOS, a
TCP link for the simulator, and a client that hands you each plate's forces, moments and centre of pressure in SI
units. You need CMake 3.16 or later and a C++17 compiler (Visual Studio 2022, MinGW-w64, GCC or Clang).

## 1. Build the library and the sample program

```sh
git clone https://github.com/movetrics/sdk
cmake -S sdk/cpp -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --config Release
```

## 2. Start a simulated FDT

No FDT on your desk? The SDK's simulator answers like one (it needs Python 3.10 or later):

```sh
pip install "movetrics-fdt[serial] @ git+https://github.com/movetrics/sdk#subdirectory=python"
movetrics-fdt simulate --tcp 7800 --signal cmj
```

It prints `READY 127.0.0.1:7800`. Leave it running.

## 3. Run the sample program

```sh
build/fdt_sample_client tcp:127.0.0.1:7800 --rate 1000 --seconds 5
```

(With Visual Studio the program is in `build/Release/`.) It prints the firmware version, the plates the FDT found,
then each plate's latest forces, moments and centre of pressure twice a second, and a summary when it stops:
samples per plate, gaps, events.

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

In CMake: `add_subdirectory(sdk/cpp movetrics_fdt)` and `target_link_libraries(your_app PRIVATE movetrics::fdt)`.

## 5. Use your FDT instead

Plug the FDT in with USB-C and give its port instead of `tcp:...`: `COM3` on Windows, `/dev/ttyUSB0` on Linux,
`/dev/cu.usbserial-XXXX` on macOS. The client opens it at 1,500,000 baud, 8N1, no flow control.

To test your program's serial path without hardware on Windows, connect a virtual COM pair (for example com0com,
`COM10` and `COM11`), start the simulator on one end and open the other:

```sh
movetrics-fdt simulate --serial COM11 --plates 4
build\Release\fdt_sample_client COM10 --rate 1000
```

## What you get

Each `Sample` has `t`, `plate`, `fx fy fz` (N), `mx my mz` (N·m), `cop_x cop_y` (m, NaN below 50 N), the FDT
`stamp` and the six `raw` integers. `poll()` also returns an `Event` for each sync edge and a `Gap` before the first
sample after a hole. Use one client from one thread and call `poll()` every few milliseconds to keep up with the
stream. [Names, units and axes](../../concepts/units-and-axes/).

The client, the sample program and a sketch of how FDT samples map to a motion capture program's force plate
channels are in [`cpp/`](https://github.com/movetrics/sdk/tree/main/cpp); its README lists every call.

**Tested on:** the shared byte vectors that every Movetrics client passes, a scripted FDT, and the simulator end to
end over TCP and a pseudo-terminal, with two and four plates (simulated); built with GCC, Clang, MinGW-w64, Visual
Studio 2022 and Apple Clang. Not yet run against a real FDT; it sends the same bytes as the Python client, which was. [What is
tested](../../concepts/tested/).
