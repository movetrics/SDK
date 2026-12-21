# Movetrics SDK

**Force plate data in the tools you already use.** F1-3D force plates measure how a person pushes on the ground, up to 2,000 times a second per plate. The plates connect to the FDT (Force Data Terminal), which sends their measurements to a host: your computer or phone. This SDK (software development kit) gets that data into Excel, Python, MATLAB, C++, OpenSim, Lab Streaming Layer, a browser, your own app, or an AI assistant. Every route uses the same names, units and clock. The SDK is free and open source under Apache 2.0.

![Where the SDK sits: plates feed the FDT; live data reaches the SDK over USB-C or Bluetooth, recordings go through Studio or the app to Movetrics Cloud, analog voltages come back through the SDK](site/public/diagrams/data-path.svg)

**Docs: [developers.movetrics.com](https://developers.movetrics.com)** · **Building with an AI assistant? Paste the [start prompt](START_PROMPT.md).** · **New here? [The SDK in two minutes](https://developers.movetrics.com/start/two-minutes/)**

## Try it in one minute, no plate needed

You need Python 3.10 or newer. The SDK includes a simulator, a program that behaves like a real FDT with plates, so you can try everything before you touch hardware.

1. Install the Python package and start the simulated FDT. `--signal cmj` puts a virtual person on the plates who keeps doing countermovement jumps (a dip, then a jump). Leave this terminal running.

```sh
pip install "movetrics-fdt[serial] @ git+https://github.com/movetrics/sdk#subdirectory=python"
movetrics-fdt simulate --tcp 7800 --signal cmj      # a virtual FDT with someone jumping on it
```

2. Save this program as a Python file and run it in a second terminal.

```python
import asyncio
from movetrics_fdt import FdtClient, TcpTransport, Sample

async def main():
    async with FdtClient(TcpTransport("127.0.0.1", 7800)) as fdt:   # real FDT: SerialTransport("COM3")
        await fdt.set_rate(2000)
        await fdt.start_stream()
        async for s in fdt.samples():
            if isinstance(s, Sample) and s.plate == 1 and s.stamp % 1000 == 0:   # every 0.1 s
                print(f"t={s.t:5.1f} s   fz={s.fz:6.0f} N")
            if getattr(s, "t", 0) > 4:
                break
        await fdt.stop_stream()

asyncio.run(main())
```

You should see plate 1's vertical force `fz` printed every 0.1 s for the first 4 seconds. The `stamp` in `s.stamp % 1000` is the FDT's clock in steps of 0.1 ms, so the test picks one sample every 0.1 s.

Plate 1 carries about 380 N, half of the virtual person's 750 N. At t = 2 s the person dips (about 150 N), pushes off (about 860 N), leaves the ground for 0.45 s (0 N) and lands (a spike above 1,300 N). The picture below shows the force of both plates added together, so its values are about twice as high.

![The simulated jump: standing at 750 N, a dip, a push-off to about 1,800 N, 0.45 s in the air, a landing spike](site/public/diagrams/cmj.svg)

**With a real FDT**, the same program reads real plates. In the program, replace `TcpTransport("127.0.0.1", 7800)` with `SerialTransport("COM3")` (use your port name), and import `SerialTransport` instead of `TcpTransport`. Close Movetrics Studio first, because only one program can use the FDT at a time.

The `[serial]` part of the install command is an extra, an optional add-on. Other extras are `ble` for Bluetooth, `c3d` for C3D files (the motion capture file format) and `lsl` for Lab Streaming Layer (LSL, which records data streams from several devices on one clock).

## Pick your path

Find your goal in the left column.

| You want | Go to |
|---|---|
| Results and recordings from Movetrics Cloud (the online service that stores recordings and computes results) in a spreadsheet | [Excel in 5 minutes](https://developers.movetrics.com/start/excel/) |
| Live data from the plates, or files exported by Movetrics Studio (the desktop recorder), in Python or MATLAB | [Python](https://developers.movetrics.com/start/python/) · [MATLAB](https://developers.movetrics.com/start/matlab/) |
| The plates recorded together with EMG, EEG or cameras, in sync | [Record with EMG and cameras](https://developers.movetrics.com/start/emg-and-cameras/) |
| C3D files and external-load files for OpenSim, Visual3D or Pose2Sim | [OpenSim and Pose2Sim](https://developers.movetrics.com/start/opensim/) |
| The plates added to a camera system's C3D file (NOKOV, OptiTrack, Qualisys, Vicon), placed in the lab and lined up in time | [Plates in your camera's C3D](https://developers.movetrics.com/start/camera-c3d/) |
| The plates used with NOKOV XINGYING motion capture: a force file for every take, XINGYING started from your program, or the plates shown inside XINGYING | [Work with NOKOV XINGYING](https://developers.movetrics.com/start/nokov/) |
| A web app that reads the FDT over USB or Bluetooth (Web Serial, Web Bluetooth) | [TypeScript client](ts/) and [web example](examples/web/) |
| A desktop program in C++ on Windows, Linux or macOS | [C++ in 5 minutes](https://developers.movetrics.com/start/cpp/) and [C++ client](cpp/) |
| Your own client in another language, or FDT support inside your own software | The [specification](docs/), the [test vectors](vectors/) and the [simulator](https://developers.movetrics.com/start/simulator/) |
| An AI assistant that builds it for you | Paste the [start prompt](START_PROMPT.md). The assistant then reads the [guide for AI agents](AGENTS.md). |

## Why you can trust the numbers

![One specification, one set of test data, every client](site/public/diagrams/contract.svg)

- **One specification, four clients, the same test data.** A client is the SDK's library for one language: Python, TypeScript, MATLAB and C++. Python, TypeScript and C++ pass all 53 byte-level cases (input bytes and the values expected from them). All four clients pass the checksum, stream, vocabulary (names and units) and sync cases they read. The [conformance matrix](CONFORMANCE.md) shows which client reads which file. A client you write in any other language is correct when it passes the same cases.
- **Checked against references outside the SDK (measured).** On real recordings, the centre of pressure (CoP, the point on the plate where the force acts) is within 0.28 mm rms (root mean square, a kind of average difference) of Movetrics Studio's own figures. In C3D files read back by ezc3d, the library OpenSim uses, it is within 0.24 to 0.29 mm rms of Studio's CSV of the same recording.
- **Only safe commands.** The clients send eight commands: start and stop the stream, set the rate, read the status and the version, keep the FDT awake (keep-alive), and set and read the sync mode. They refuse firmware updates, calibration writes and resets before a byte leaves the computer.
- **Nothing hidden.** Time comes from the FDT's clock. Gaps (missing samples) are reported and never filled. Every Movetrics Cloud result names the method and version that computed it.
- **Run on real hardware.** The Python client has streamed two plates from a real FDT at 2,000 samples per second each over USB without losing a sample, and has also streamed over Bluetooth at lower rates (measured, 2 November 2026). Everything else runs against the simulator, recorded bytes and real Movetrics Studio exports. Every page labels its claims: measured (a real FDT or recording), simulated (the simulator) or not yet measured. [What has been tested](https://developers.movetrics.com/concepts/tested/)

## What is in this repository

| Folder | What it holds |
|---|---|
| [`python/`](python/) | Python package `movetrics-fdt`: live client (USB, Bluetooth, TCP), readers for Movetrics Studio files, writers for CSV, C3D and OpenSim, LSL and the LSL relay for web pages, sync alignment, NOKOV XINGYING take sync and a client for NOKOV's SDK, a simulator and a Movetrics Cloud client. The core needs only Python's standard library. |
| [`ts/`](ts/) | TypeScript package `movetrics-fdt-sdk`: client for browsers and Node, LSL through the relay, no runtime dependencies. |
| [`matlab/`](matlab/) | MATLAB toolbox `+movetrics`: live stream, LSL, Studio files, Cloud API. |
| [`cpp/`](cpp/) | C++17 library and sample program: live stream over USB (Windows COM ports, Linux, macOS) or TCP, CMake, no dependencies. |
| [`excel/`](excel/) | Ready workbook and Power Query code for Movetrics Cloud. |
| [`examples/`](examples/) | Small complete programs: stream reader, recorder, LSL outlet, Cloud results, browser page. |
| [`docs/`](docs/) | The specification: the USB and Bluetooth links, how messages are framed, commands, the data stream, status, names and units, files, sync, analog outputs, NOKOV XINGYING. |
| [`vectors/`](vectors/) | Shared test vectors: input bytes and the values a client must get from them. |
| [`contracts/`](contracts/) | Machine-readable definitions: names and units, what each firmware version can do, the analog output scale, the Cloud API (OpenAPI). |
| [`site/`](site/) | The source of developers.movetrics.com. |

## Run the tests

Run these from the repository root. Each line tests one client and needs that language's tools: Python 3.10 or newer, Node 22.18 or newer, GNU Octave, and CMake 3.16 or newer with a C++17 compiler.

```sh
(cd python && python3 -m unittest discover -s tests -t .)
(cd ts && npm install && npm test)
(cd matlab && octave-cli --eval "run tests/run_tests.m")
(cmake -S cpp -B cpp/build && cmake --build cpp/build && cd cpp/build && ctest --output-on-failure)
```

## Licence, security, contributing

Apache 2.0: see the [licence](LICENSE) and the [notices](NOTICE). Report a vulnerability privately as described in the [security policy](SECURITY.md). Issues and pull requests are welcome; the [contributing guide](CONTRIBUTING.md) explains how changes are checked. The F1-3D plates and the FDT are made by Nur Engineering GmbH; Movetrics makes the software. The Movetrics name and logo in `site/` are trademarks and are not covered by the Apache licence; the fonts there carry their own SIL Open Font Licence files.
