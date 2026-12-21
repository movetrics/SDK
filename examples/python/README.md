# Python examples

These Python scripts show how to use the SDK's Python client in `../../python`. Each one is a complete small program.

The FDT (Force Data Terminal) is the box the force plates connect to.

| Script | What it does |
|---|---|
| `read_stream.py` | reads the FDT over USB, prints the first frames of the stream, then stops it |
| `ble_status.py` | connects over Bluetooth and prints the status of the Bluetooth bridge and the FDT |
| `record_csv.py` | records the stream over USB to a CSV file |
| `lsl_stream.py` | sends the stream to Lab Streaming Layer (LSL), from a real FDT or the simulator |
| `cloud_results.py` | reads results and one recording's samples from Movetrics Cloud |

`read_stream.py` and `ble_status.py` send only GET_STATUS, START_STREAM and STOP_STREAM. They do not send KEEP_ALIVE, and they do not send any write, calibration, firmware or reset command.

Those two scripts use the client calls that have run on a real FDT (2,000 samples per second per plate over USB, no lost sample; measured). The scripts themselves are checked with `python3 -m py_compile` and the package's tests, which use a fake FDT; run against an FDT they are not yet measured.

## Setup

From this directory, install the package in editable mode (your changes to the package take effect without reinstalling). Choose the line for your connection; the part in square brackets is an optional add-on:

    python3 -m pip install -e "../../python[serial]"   # USB, needs pyserial
    python3 -m pip install -e "../../python[ble]"      # BLE bridge, needs bleak
    python3 -m pip install -e "../../python[lsl,serial]"   # lsl_stream.py (Lab Streaming Layer), needs pylsl

Python 3.10 or newer is required.

## read_stream.py: USB serial

    python3 read_stream.py /dev/ttyUSB0 --seconds 5 --show 10

The script asks for the status (GET_STATUS), prints the serial settings the FDT reports, starts the stream, prints the first
frames, and stops the stream after the given time. Each plate's first frame carries timeStamp 0 and is
marked as a placeholder, not a measurement (on a two-plate FDT, the first two frames). Port names: `/dev/ttyUSB0` or similar on Linux, `COM3` or similar on Windows. The
serial settings are 1,500,000 baud, 8N1, no flow control.

The printed values are the integers exactly as the FDT sends them.

## ble_status.py: BLE bridge

    python3 ble_status.py Movetrics-BLE
    python3 ble_status.py AA:BB:CC:DD:EE:FF

The script connects to the FDT's Bluetooth bridge (the part of the FDT that handles Bluetooth) by its advertised name or by its address, prints the bridge's status line, and prints one line
per GET_STATUS record. For a bridge 1.4 or later that is not yet paired, add `--pair` (see the script's header). The script refuses a bridge whose status line does not say `mode=UART`
(`../../docs/02-transports.md` section 2.6). When a session that sent commands ends, the bridge sends STOP to the
FDT (`../../docs/02-transports.md` section 2.5); from bridge 1.4 it does so only when the session's last stream command was START (section 2.12). On a real FDT (bridge 1.3.1.0) a link dropped without STOP left the stream stopped (measured).

## record_csv.py: record to CSV

    python3 record_csv.py COM5 --rate 2000 --cutoff 0 --seconds 10 --out jump.csv

Records 10 seconds at 2,000 frames per second per plate with the low-pass filter off. The CSV columns are the integers as the FDT sends them: `Fy` and `Mx` have the opposite sign to Movetrics Studio exports. Close Movetrics Studio first, because only one program can command the FDT at a time. `--rate` needs Movetrics firmware 1.2.8.0 or later. The script is tested against a fake FDT; it is not yet measured against a real one.

## lsl_stream.py: stream to LSL

    python3 lsl_stream.py --port COM3 --rate 2000
    python3 lsl_stream.py --simulate --rate 2000

The first line streams a real FDT, the second a simulated one, with nothing to plug in. Record the streams with LabRecorder.

## cloud_results.py: Movetrics Cloud

    export MOVETRICS_TOKEN=mvt_...
    python3 cloud_results.py --since 2026-10-01

Make the token in Movetrics Cloud under Account > Access tokens, and never put it in the script. The script prints one line per result, with its method and version, then the channels of the newest recording.

## Errors

`read_stream.py` and `ble_status.py` print the error and exit with status 1 for a client error, a missing extra, or an OS error.
Ctrl+C exits with status 130.
