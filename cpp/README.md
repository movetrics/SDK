# Movetrics FDT client for C++

Use this C++ library to read live force data from a Movetrics FDT in your own program: forces, moments and centre of pressure per plate.

The FDT (Force Data Terminal) is the box the force plates connect to. The computer that talks to it is the host. The library gives you:

- the USB serial link to the FDT on Windows, Linux and macOS,
- a TCP link for the SDK's simulator (a program that behaves like an FDT),
- a client that sets the sample rate, starts and stops the stream, and returns each plate's forces, moments and centre of pressure (CoP, the point on the plate where the force acts) in SI units.

It is written in C++17, has no dependencies and builds with CMake. Apache 2.0.

This program prints one second of vertical force for each plate:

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

Start with `examples/sample_client.cpp`. It connects, prints the firmware versions and the plates the FDT found, sets the rate, streams, prints each plate's latest values twice a second, and stops cleanly on Ctrl-C. Run it like this:

```sh
fdt_sample_client COM3 --rate 1000 --seconds 10       # Windows; /dev/ttyUSB0 on Linux, /dev/cu.usbserial-XXXX on macOS
fdt_sample_client tcp:127.0.0.1:7800                  # the simulator
```

The output looks like this. `GET_STATUS 86x3` means that the status reply held three records of 86 bytes (one general record and one for each of the two plates).

```text
firmware  FDT 1.2.8.20, Bluetooth bridge 000.000.000
plates    1, 2 (GET_STATUS 86x3)
rate      1000 frames per second per plate, low-pass off
    t (s) plate    Fx (N)    Fy (N)    Fz (N)  Mx (N*m)  My (N*m)  Mz (N*m) CoPx (mm) CoPy (mm)
   1.2490     1      -6.0      -6.0     387.0     -7.00     -2.00      0.00       5.6      17.6
   1.2490     2      -4.0      -6.0     365.0     -7.00      2.00      0.00      -5.2      18.7
stopped: plate 1 2250 samples (1000.0/s); plate 2 2250 samples (1000.0/s); 0 gaps (0 frames missing), ...
```

Options:

- `--rate`: samples per second per plate, 50 to 2,000 (at most 1,000 with four plates).
- `--cutoff`: the cutoff frequency in Hz of the FDT's low-pass filter; 0 turns the filter off.
- `--seconds`: how long to stream; 0 means until Ctrl-C.
- `--sync`: the sync mode, for FDTs with a sync jack (the connector that syncs the FDT with other equipment): `off`, `events`, `master`, `pulses`, `start-on-rise`, `gate`.
- `--print-ms`: how often to print, in milliseconds.

## Without an FDT

You can work without hardware: the SDK's simulator behaves like an FDT on a TCP port, a serial port or a pseudo-terminal. Install it and start it:

```sh
pip install "movetrics-fdt[serial] @ git+https://github.com/movetrics/sdk#subdirectory=python"
movetrics-fdt simulate --tcp 7800                    # then: fdt_sample_client tcp:127.0.0.1:7800
movetrics-fdt simulate --tcp 7800 --plates 4         # four plates
movetrics-fdt simulate --serial COM11 --plates 2     # Windows: one end of a com0com pair; open COM10 in your program
```

With `--serial`, your program opens a COM port exactly as it opens the FDT's, so your serial code is tested too. On Windows, you need a virtual port pair such as com0com, which connects `COM10` <-> `COM11`: the simulator opens one end and your program the other. [Chapter 20](../docs/20-simulator.md) lists the simulator's signals, faults and sync options.

## What you get

`poll()` returns a list of items. Each item is one of these:

| Item | Fields |
|---|---|
| `Sample` | `t` (s), `plate`, `fx fy fz` (N), `mx my mz` (N·m), `cop_x cop_y` (m from the plate centre; NaN when the vertical force is below 50 N), `stamp` (the FDT's clock in 0.1 ms ticks, unwrapped so it keeps counting up), `raw` (the six integers as the FDT sends them) |
| `Event` | a signal change at SYNC IN or SYNC OUT, or a clipped channel (a value outside the measuring range): `t`, `name`, `type`, `source`, `count`, `stamp`, `offset_us` |
| `Gap` | missing samples in one plate's stream: `plate`, `start_t`, `end_t`, `missing` frames |

The signs and units are the ones every Movetrics client uses ([chapter 19](../docs/19-vocabulary-and-units.md)). If your code converts the values itself, use `read_records()`, which gives the frames as the FDT sends them.

The client sends eight commands and no others: `firmware_version()`, `status()`, `set_rate()`, `start_stream()`, `stop_stream()`, `keep_alive()`, `set_sync_mode()` and `get_sync_mode()`. [Chapter 4](../docs/04-host-commands.md) describes each. `set_rate()` needs firmware 1.2.8.0 or later and says so otherwise.

Use one `Client` from one thread. Call `poll()` often enough to keep up: two plates at 2,000 frames per second are 96 kB/s. Frames that arrive while a command waits for its reply are kept for the next `poll()`.

Errors are C++ exceptions:

| Exception | Meaning |
|---|---|
| `TransportError` | the USB or TCP link failed |
| `TimeoutError` | no reply from the FDT |
| `NackError` | the FDT refused a command (with its code and name) |
| `std::invalid_argument` | a value is out of range; nothing is sent |

## In a motion capture program

`examples/mocap_adapter.hpp` shows how to turn FDT samples into the data a motion capture program expects from a digital force plate:

- AMTI-like channels (force on the plate, z down, moments about the centre of the top surface),
- C3D type-2 channels (C3D is the motion capture file format),
- force, centre of pressure and free moment in the lab's coordinates, from the plate's position and turn,
- analog blocks of sub-frames (several force samples per camera frame).

It is a starting point for a driver. The C++ tests cover it; it has not yet been run inside a motion capture program.

## How it was tested

- Every case of the shared byte vectors in `vectors/` (CRC, host frames, stream frames, status replies, sync events,
  the vocabulary), the same files the Python, TypeScript and MATLAB clients pass.
- The client against a scripted stand-in for the FDT: replies split at every byte, NACKs, timeouts, a closed link, a full queue.
- End to end against the SDK's simulator over TCP and a pseudo-terminal: two and four plates, sync pulses as event
  frames, dropped frames found as gaps, a second stream after a stop (simulated, Linux).
- Built with GCC 13 and Clang 18 with warnings as errors, with AddressSanitizer and UndefinedBehaviorSanitizer, and
  cross-built for Windows with MinGW-w64 GCC 13. The continuous integration (automatic tests) of github.com/movetrics/sdk builds it and runs these tests
  with GCC and Clang on Linux, Visual Studio 2022 on Windows and Apple Clang on macOS.
- Not yet run against a real FDT. It sends the same bytes as the Python client, which streamed two plates at 2,000
  samples per second each from a real FDT without a lost sample (measured, 2 November 2026).
