# Movetrics FDT client for C++

Live force data from a Movetrics FDT in a C++ program: the USB serial link on Windows, Linux and macOS, a TCP link
for the SDK's simulator, and a client that sets the rate, starts and stops the stream and hands you each plate's
forces, moments and centre of pressure in SI units. C++17, no dependencies, CMake. Apache 2.0.

```cpp
#include "movetrics/fdt_client.hpp"
#include <cstdio>
namespace fdt = movetrics::fdt;

fdt::Client client(fdt::open_link("COM3"));          // "/dev/ttyUSB0", or "tcp:127.0.0.1:7800" for the simulator
client.set_rate(1000, 0);                              // frames per second per plate, low-pass off
client.start_stream();
for (bool done = false; !done;) {
    for (const fdt::Item& item : client.poll(20)) {    // Sample, Event or Gap, in arrival order
        if (const auto* s = std::get_if<fdt::Sample>(&item)) {
            std::printf("t=%.4f s  plate %d  Fz=%.1f N\n", s->t, s->plate, s->fz);
            done = s->t >= 1.0;                        // one second
        }
    }
}
client.stop_stream();
```

## Build

You need CMake 3.16 or later and a C++17 compiler. It builds with Visual Studio 2022, MinGW-w64, GCC and Clang.

```sh
cmake -S cpp -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --config Release
cd build && ctest -C Release --output-on-failure
```

This builds the library `movetrics_fdt`, the sample program `fdt_sample_client` and the tests. In your own project:

```cmake
add_subdirectory(path/to/sdk/cpp movetrics_fdt)
target_link_libraries(your_app PRIVATE movetrics::fdt)
```

On Windows the library links `ws2_32` for TCP by itself. Options: `MOVETRICS_FDT_BUILD_EXAMPLES`,
`MOVETRICS_FDT_BUILD_TESTS` (both on when this folder is the top project), `MOVETRICS_FDT_WERROR`.

## The sample program

`examples/sample_client.cpp` is the place to start: it connects, prints the firmware versions and the plates the FDT
found, sets the rate, streams, prints each plate's latest values twice a second and stops cleanly on Ctrl-C.

```sh
fdt_sample_client COM3 --rate 1000 --seconds 10       # Windows; /dev/ttyUSB0 on Linux, /dev/cu.usbserial-XXXX on macOS
fdt_sample_client tcp:127.0.0.1:7800                  # the simulator
```

```text
firmware  FDT 1.2.8.20, Bluetooth bridge 000.000.000
plates    1, 2 (GET_STATUS 86x3)
rate      1000 frames per second per plate, low-pass off
    t (s) plate    Fx (N)    Fy (N)    Fz (N)  Mx (N*m)  My (N*m)  Mz (N*m) CoPx (mm) CoPy (mm)
   1.2490     1      -6.0      -6.0     387.0     -7.00     -2.00      0.00       5.6      17.6
   1.2490     2      -4.0      -6.0     365.0     -7.00      2.00      0.00      -5.2      18.7
stopped: plate 1 2250 samples (1000.0/s); plate 2 2250 samples (1000.0/s); 0 gaps (0 frames missing), ...
```

Options: `--rate` (50 to 2,000; at most 1,000 with four plates), `--cutoff` (the FDT's low-pass in Hz, 0 = off),
`--seconds` (0 = until Ctrl-C), `--sync` (FDTs with a sync jack: `off`, `events`, `master`, `pulses`,
`start-on-rise`, `gate`), `--print-ms`.

## Without an FDT

The SDK's simulator behaves like an FDT on a TCP port, a serial port or a pseudo-terminal:

```sh
pip install "movetrics-fdt[serial] @ git+https://github.com/movetrics/sdk#subdirectory=python"
movetrics-fdt simulate --tcp 7800                    # then: fdt_sample_client tcp:127.0.0.1:7800
movetrics-fdt simulate --tcp 7800 --plates 4         # four plates
movetrics-fdt simulate --serial COM11 --plates 2     # Windows: one end of a com0com pair; open COM10 in your program
```

With `--serial` your program opens a COM port exactly as it opens the FDT's, so the serial code path runs too. On
Windows, a virtual pair such as com0com (`COM10` <-> `COM11`) connects the two. [Chapter 20](../docs/20-simulator.md)
lists the simulator's signals, faults and sync options.

## What you get

| Item | Fields |
|---|---|
| `Sample` | `t` (s), `plate`, `fx fy fz` (N), `mx my mz` (N·m), `cop_x cop_y` (m from the plate centre, NaN below 50 N), `stamp` (0.1 ms ticks, unwrapped), `raw` (the six wire integers) |
| `Event` | a SYNC IN or SYNC OUT edge, or a clipped channel: `t`, `name`, `type`, `source`, `count`, `stamp`, `offset_us` |
| `Gap` | a hole in one plate's stream: `plate`, `start_t`, `end_t`, `missing` frames |

The signs and units are the ones every Movetrics client uses ([chapter 19](../docs/19-vocabulary-and-units.md)).
`read_records()` gives the wire frames instead, for code that converts itself.

The client sends the eight commands of the host protocol: `firmware_version()`, `status()`, `set_rate()`,
`start_stream()`, `stop_stream()`, `keep_alive()`, `set_sync_mode()` and `get_sync_mode()`. Each is described in
[chapter 4](../docs/04-host-commands.md); `set_rate()` needs firmware 1.2.8.0 or later and says so otherwise.

Use one `Client` from one thread, and call `poll()` often enough to keep up: two plates at 2,000 frames per second
are 96 kB/s. Frames that arrive while a command waits for its reply are kept for the next `poll()`. Errors are
exceptions: `TransportError` (the link), `TimeoutError` (no reply), `NackError` (the FDT refused a command, with its
code and name), and `std::invalid_argument` for a value out of range, before anything is sent.

## In a motion capture program

`examples/xingying_adapter.hpp` shows how FDT samples become what a motion capture program such as NOKOV XINGYING
takes from a digital force plate: AMTI-like channels (force on the plate, z down, moments about the top surface
centre), C3D type-2 channels, lab-frame force, centre of pressure and free moment from the plate's position and turn,
and analog blocks of sub-frames per camera frame. It is a starting point for a driver, tested by
the firmware; it has not been run inside XINGYING. [Chapter 24](../docs/24-nokov.md) describes XINGYING's
plate file and conventions.

## How it was tested

- Every case of the shared byte vectors in `vectors/` (CRC, host frames, stream frames, status replies, sync events,
  the vocabulary), the same files the Python, TypeScript and MATLAB clients pass.
- The client against a scripted FDT: replies split at every byte, NACKs, timeouts, a closed link, a full queue.
- End to end against the SDK's simulator over TCP and a pseudo-terminal: two and four plates, sync pulses as event
  frames, dropped frames found as gaps, a second stream after a stop (simulated, Linux).
- Built with GCC 13 and Clang 18 with warnings as errors, with AddressSanitizer and UndefinedBehaviorSanitizer, and
  cross-built for Windows with MinGW-w64 GCC 13. The CI of github.com/movetrics/sdk builds it and runs these tests
  with GCC and Clang on Linux, Visual Studio 2022 on Windows and Apple Clang on macOS.
- Not yet run against a real FDT. It sends the same bytes as the Python client, which streamed two plates at 2,000
  samples per second each from a real FDT without a lost sample (measured, 2 November 2026).
