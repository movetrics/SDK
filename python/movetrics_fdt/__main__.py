"""Command line: python -m movetrics_fdt simulate ...  (or the movetrics-fdt script after pip install).

    movetrics-fdt simulate --tcp 7800                     # a virtual FDT 1.2.8.20 on 127.0.0.1:7800
    movetrics-fdt simulate --pty /tmp/fdt --profile sync  # a serial-like device with the sync modes
    movetrics-fdt simulate --tcp 7800 --replay exam-channels.csv
    movetrics-fdt simulate --tcp 7800 --signal cmj --sync-pulse-s 1 --clock-ppm 30 --drop-every 500
    movetrics-fdt simulate --serial COM11 --plates 4      # one end of a virtual COM pair (com0com on Windows)
    movetrics-fdt lsl-relay                               # a web page's FDT stream on to LSL (ws://127.0.0.1:7812)
    movetrics-fdt nokov-record --serial COM3              # FDT takes cut by NOKOV XINGYING's start/stop (docs/24)
    movetrics-fdt nokov-analog-setup                      # the FDT's analog outputs as a XINGYING force plate
    movetrics-fdt nokov-forceplate-ini --plate 0,300 --plate 400,300 --out forceplate.ini   # XINGYING's plate file
    movetrics-fdt nokov-stream --server 10.1.1.198        # XINGYING's SDK stream (NOKOV's library, experimental)
    movetrics-fdt merge-c3d take.c3d take-fdt.c3d         # the FDT's plates into a camera system's C3D (docs/25)
"""

from __future__ import annotations

import argparse
import asyncio
import math
import sys
from collections.abc import Callable

from . import __version__
from .simulator import PROFILES, Faults, StudioReplay, Synthetic, VirtualFdt
from .simulator_io import serve_pty, serve_serial, serve_tcp


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="movetrics-fdt", description=f"Movetrics FDT tools, SDK {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)
    sim = commands.add_parser("simulate", help="run a virtual FDT that speaks the real protocol")
    where = sim.add_mutually_exclusive_group(required=True)
    where.add_argument("--tcp", type=int, metavar="PORT", help="listen on 127.0.0.1:PORT (0 picks a free port)")
    where.add_argument("--pty", metavar="PATH", help="create a pseudo-terminal at PATH (Linux, macOS)")
    where.add_argument("--serial", metavar="PORT",
                       help="serve on a serial port, such as one end of a com0com pair on Windows (needs pyserial)")
    sim.add_argument("--host", default="127.0.0.1", help="address for --tcp (default 127.0.0.1)")
    sim.add_argument("--profile", choices=sorted(PROFILES), default="1.2.8.20", help="firmware line to behave like")
    sim.add_argument("--signal", choices=("stand", "cmj", "empty"), default="stand")
    sim.add_argument("--bodyweight", type=float, default=750.0, help="N, for --signal stand and cmj")
    sim.add_argument("--replay", metavar="CSV", help="replay a Movetrics Studio -channels.csv instead")
    sim.add_argument("--fill-gaps", action="store_true", help="with --replay: send frames through the file's gaps")
    sim.add_argument("--plates", type=int, choices=(1, 2, 3, 4), default=2,
                     help="plates on the chain (default 2); with 3 or 4 a second person stands on plates 3 and 4")
    sim.add_argument("--drop-every", type=int, default=0, metavar="N", help="drop one frame in N")
    sim.add_argument("--hold", nargs=2, type=float, metavar=("AT_S", "FOR_S"), help="send nothing for FOR_S s from AT_S")
    sim.add_argument("--clock-ppm", type=float, default=0.0, help="FDT clock runs this many ppm fast")
    sim.add_argument("--scale", type=float, default=1.0, help="multiply every load (20 provokes the int16 wrap)")
    sim.add_argument("--asleep", action="store_true", help="start asleep (pads off), as 5 minutes after the last command")
    sim.add_argument("--sync-pulse-s", type=float, default=0.0, metavar="S",
                     help="drive SYNC IN with a 5 ms pulse every S seconds (needs --profile sync to be seen)")
    relay = commands.add_parser("lsl-relay", help="pass the FDT stream of a web page on to Lab Streaming Layer")
    relay.add_argument("--port", type=int, default=7812, help="listen on 127.0.0.1:PORT (default 7812; 0 picks a free port)")
    relay.add_argument("--allow-origin", action="append", default=[], metavar="ORIGIN",
                       help="also accept pages from ORIGIN, e.g. https://lab.example.org (pages from localhost always are)")
    relay.add_argument("--device", help="label for this FDT when more than one streams on the network; wins over the page's")
    relay.add_argument("--latency-ms", type=float, default=0.0, help="a measured constant delay to subtract from every stamp")

    listen = commands.add_parser("nokov-listen", help="show NOKOV XINGYING's Remote Trigger messages as they arrive")
    listen.add_argument("--port", type=int, default=7061, help="UDP port XINGYING broadcasts to (default 7061)")
    control = commands.add_parser("nokov-control", help="start or stop a recording in NOKOV XINGYING (Remote Control)")
    control.add_argument("action", choices=("start", "stop"))
    control.add_argument("--host", required=True, help="the XINGYING computer (or a broadcast address)")
    control.add_argument("--port", type=int, default=7060, help="XINGYING's Remote Control port (default 7060)")
    control.add_argument("--name", required=True, help="take name")
    control.add_argument("--database-path", help="for start: XINGYING's working directory for the take (required)")
    control.add_argument("--notes", default="")
    control.add_argument("--spaced-path", action="store_true",
                         help='for start: write the path as "<Database Path" like the XINGYING 4.5/4.6 manual, '
                              'if XINGYING ignores the default "<DatabasePath"')
    record = commands.add_parser("nokov-record", help="record FDT takes cut by NOKOV XINGYING's Remote Trigger")
    where = record.add_mutually_exclusive_group(required=True)
    where.add_argument("--serial", metavar="PORT", help="the FDT's serial port (COM3, /dev/tty.usbserial-...)")
    where.add_argument("--tcp", metavar="HOST:PORT", help="an FDT simulator (movetrics-fdt simulate --tcp PORT)")
    record.add_argument("--rate", type=int, default=2000, help="frames per second per plate (default 2000)")
    record.add_argument("--out", default="nokov-takes", help="folder for the takes (default ./nokov-takes)")
    record.add_argument("--trigger-port", type=int, default=7061, help="XINGYING's Remote Trigger port (default 7061)")
    record.add_argument("--format", choices=("csv", "c3d"), default="csv",
                        help="c3d holds only the moments in which every plate has a sample; the csv comes as well when there are others")
    record.add_argument("--configuration", metavar="CSV", help="a Movetrics Studio -configuration.csv of the same set-up: where the "
                        "plates lie and which model they are (without it: two F1-3D side by side on ports 1 and 2)")
    record.add_argument("--preroll", type=float, default=2.0,
                        help="seconds of stream kept in memory, so a trigger that arrives late still finds its start (default 2)")
    record.add_argument("--max-take", type=float, default=600.0, help="close a take after this many seconds without a stop")
    record.add_argument("--lsl", action="store_true", help="also publish the FDT on LSL, with the triggers as markers")
    record.add_argument("--device", help="LSL label for this FDT (with --lsl)")
    setup = commands.add_parser("nokov-analog-setup", help="what to enter in XINGYING for the FDT's analog outputs")
    setup.add_argument("--firmware", help="the FDT's STM32 firmware version, to check the moment outputs")
    setup.add_argument("--plates", default="1,2", help="plates on the analog board (default 1,2)")
    setup.add_argument("--json", action="store_true", help="print the worksheet as JSON")
    ini = commands.add_parser("nokov-forceplate-ini", help="the FDT's F1-3D plates in XINGYING's force plate file")
    ini.add_argument("--plate", action="append", required=True, metavar="X,Y[,TURN]",
                     help="one per FDT plate, in plate order: the top surface centre in the lab in mm, and the turn of "
                          "the plate's +x from the lab's +x in degrees, counterclockwise seen from above (default 0)")
    ini.add_argument("--height", type=float, default=0.0, metavar="MM",
                     help="height of the top surfaces in the lab (z, mm; default 0)")
    ini.add_argument("--type", default=None, help="the type name for XINGYING (default: Movetrics F1-3D)")
    ini.add_argument("--serial", action="append", default=[], help="one per plate, in plate order (default: FDT plate N)")
    ini.add_argument("--keep", metavar="FILE", help="an existing forceplate.ini whose plates come first, unchanged")
    ini.add_argument("--out", metavar="FILE", help="write the file here (default: print it)")
    ini.add_argument("--replace", action="store_true", help="overwrite --out if it exists")
    check = commands.add_parser("nokov-sdk-check", help="load NOKOV's SDK library and check its data layout (experimental)")
    check.add_argument("--library", help="path of libnokov_sdk.so (default: the MOVETRICS_NOKOV_SDK variable)")
    stream = commands.add_parser("nokov-stream", help="print XINGYING's SDK stream through NOKOV's library (experimental)")
    stream.add_argument("--server", required=True, help="the address XINGYING broadcasts on (its data broadcast panel)")
    stream.add_argument("--library", help="path of libnokov_sdk.so (default: the MOVETRICS_NOKOV_SDK variable)")
    stream.add_argument("--seconds", type=float, default=0.0, help="stop after this many seconds (default: Ctrl-C)")
    stream.add_argument("--wait-force-plates", type=int, metavar="MS",
                        help="call the library's WaitForForcePlateInit with this value after connecting")
    _merge_parser(commands)
    return parser


def _merge_parser(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    merge = commands.add_parser("merge-c3d", help="add the FDT's plates to a camera system's C3D of the same take",
                                description="One C3D with the camera's markers untouched and the FDT's plates as "
                                            "standard force platforms, with how the clocks were lined up and how "
                                            "well (docs/25). Needs ezc3d: pip install 'movetrics-fdt[c3d]'.")
    merge.add_argument("camera", help="the camera system's .c3d of the take")
    merge.add_argument("fdt", help="the FDT recording of the same take: this SDK's .c3d or .csv, or a Studio export")
    merge.add_argument("-o", "--out", help="the combined file (default: <camera>-movetrics.c3d next to the camera file)")
    merge.add_argument("--check", action="store_true", help="say what the merge would do and write nothing")
    merge.add_argument("--setup", metavar="JSON", help="plate setup saved from an earlier take with taps (--save-setup)")
    merge.add_argument("--save-setup", metavar="JSON", help="save where the plates lie and which way round (needs taps)")
    merge.add_argument("--corners", action="append", default=[], metavar="PLATE=A,B,C,D",
                       help="the four corner markers of a plate, any order; repeat per plate (default: found by shape)")
    merge.add_argument("--marker-height", type=float, default=0.0, metavar="MM",
                       help="how far the corner markers' centres sit above the plate's top (default 0)")
    merge.add_argument("--up", default="auto", help="the lab's up axis: auto (default), x, y, z, -x, -y or -z")
    merge.add_argument("--align", default="auto", choices=("auto", "edges", "taps", "trigger", "offset"),
                       help="how to line up the clocks (default auto: edges, then taps, then XINGYING's trigger)")
    merge.add_argument("--fdt-start-ms", type=float, metavar="MS",
                       help="line up by hand: the FDT's first sample this many ms after the camera file's first frame")
    merge.add_argument("--edge", default="sync_in_rise", help="the FDT event that carries the camera's sync pulses")
    merge.add_argument("--edge-delay-ms", type=float, default=0.0, metavar="MS",
                       help="the camera's sync output delay after its frame 0, if you measured it (default 0)")
    merge.add_argument("--tap-marker", help="the rod's tip marker (default: a marker named like rod, tap, tip or wand)")
    merge.add_argument("--rod-top-marker", help="a second rod marker, near its top, for the slanted-push check")
    merge.add_argument("--analog-rate", type=float, metavar="HZ",
                       help="analog rate for a camera file without analog channels (default: the camera rate's "
                            "smallest multiple at or above the FDT rate)")
    merge.add_argument("--fill-gaps", action="store_true", help="bridge holes in the FDT recording by straight lines")
    merge.add_argument("--force", action="store_true", help="write even when the verdict is REJECTED (errors stay in the file)")
    merge.add_argument("--json", action="store_true", help="print the report as JSON")


def _merge_c3d(args: argparse.Namespace) -> int:
    import importlib.util
    from pathlib import Path

    if importlib.util.find_spec("ezc3d") is None or importlib.util.find_spec("numpy") is None:
        print("error: merge-c3d needs ezc3d and numpy: pip install \"movetrics-fdt[c3d] @ "
              "git+https://github.com/movetrics/sdk#subdirectory=python\"", file=sys.stderr)
        return 2
    from .mocap import MergeError, merge_c3d

    corners = {}
    for item in args.corners:
        plate, _, names = item.partition("=")
        if not plate.strip().isdigit() or len(names.split(",")) != 4:
            print(f"error: --corners takes PLATE=A,B,C,D, got {item!r}", file=sys.stderr)
            return 2
        corners[int(plate)] = [name.strip() for name in names.split(",")]
    camera = Path(args.camera)
    out = None if args.check else Path(args.out) if args.out else camera.with_name(f"{camera.stem}-movetrics.c3d")
    report_path = None if out is None else Path(str(out) + ".merge.json")
    try:
        report = merge_c3d(camera, args.fdt, out, setup=args.setup, corners=corners or None,
                           marker_height_mm=args.marker_height, lab_up=args.up, align=args.align,
                           fdt_start_ms=args.fdt_start_ms, edge_event=args.edge, edge_delay_ms=args.edge_delay_ms,
                           tap_marker=args.tap_marker, rod_top_marker=args.rod_top_marker,
                           analog_rate_hz=args.analog_rate, fill_gaps=args.fill_gaps, save_setup=args.save_setup,
                           report_path=report_path, force=args.force)
    except MergeError as error:
        report = error.report
        if report is None:
            print(f"error: {error}", file=sys.stderr)
            return 2
    except (OSError, KeyError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    print(report.to_json() if args.json else report.text())
    if report_path is not None and report_path.exists() and not args.json:
        print(f"Report   {report_path}")
    return 2 if report.verdict == "REJECTED" else 0


def _nokov(args: argparse.Namespace) -> int:
    import json

    from . import nokov

    if args.command in ("nokov-sdk-check", "nokov-stream"):
        return _nokov_sdk(args)
    if args.command == "nokov-forceplate-ini":
        return _nokov_forceplate_ini(args)
    if args.command == "nokov-analog-setup":
        try:
            sheet = nokov.analog_worksheet(args.firmware, tuple(int(p) for p in args.plates.split(",")))
        except ValueError as error:
            print(f"error: {error}", file=sys.stderr)
            return 2
        print(json.dumps(sheet, indent=2, ensure_ascii=False) if args.json else nokov.format_worksheet(sheet))
        return 0
    if args.command == "nokov-control":
        try:
            if args.action == "start":
                if not args.database_path:
                    print("error: start needs --database-path (XINGYING's working directory)", file=sys.stderr)
                    return 2
                message = nokov.capture_start_message(
                    args.name, args.database_path, notes=args.notes,
                    path_element="Database Path" if args.spaced_path else "DatabasePath")
            else:
                message = nokov.capture_stop_message(args.name, notes=args.notes)
        except ValueError as error:
            print(f"error: {error}", file=sys.stderr)
            return 2
        sent = nokov.send_capture_message(message, args.host, args.port)
        print(f"sent Capture{args.action.title()} {args.name!r} to {args.host}:{args.port} ({sent} bytes)")
        return 0
    if args.command == "nokov-record" and args.format == "c3d":
        import importlib.util

        if importlib.util.find_spec("ezc3d") is None:  # say so now, not after the first take
            print('error: --format c3d needs ezc3d: pip install "movetrics-fdt[c3d,serial] @ '
                  'git+https://github.com/movetrics/sdk#subdirectory=python"', file=sys.stderr)
            return 2
    from .errors import FdtError

    try:
        asyncio.run(_nokov_listen(args) if args.command == "nokov-listen" else _nokov_record(args))
    except KeyboardInterrupt:
        return 0
    except (OSError, FdtError) as error:  # no FDT on that port, the trigger port taken, ...
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


def _nokov_forceplate_ini(args: argparse.Namespace) -> int:
    from pathlib import Path

    from . import nokov

    if args.serial and len(args.serial) != len(args.plate):
        print(f"error: {len(args.serial)} serials for {len(args.plate)} plates", file=sys.stderr)
        return 2
    try:
        plates = list(nokov.read_forceplate_ini(Path(args.keep).read_bytes())) if args.keep else []
        kept = len(plates)
        for number, spec in enumerate(args.plate, start=1):
            values = [float(part) for part in spec.split(",")]
            if len(values) not in (2, 3) or not all(math.isfinite(value) for value in values):
                raise ValueError(f"--plate {spec!r}: give X,Y or X,Y,TURN (mm, mm, degrees)")
            plates.append(nokov.f1_3d_plate(number, (values[0], values[1], args.height),
                                            values[2] if len(values) == 3 else 0.0,
                                            plate_type=args.type or nokov.F1_3D_TYPE,
                                            serial=args.serial[number - 1] if args.serial else None))
        data = nokov.forceplate_ini(plates)
        if args.out is None:
            sys.stdout.flush()
            sys.stdout.buffer.write(data)  # bytes as they are: Windows line ends, no re-encoding
            return 0
        out = Path(args.out)
        if out.exists() and not args.replace:
            raise ValueError(f"{out} exists; choose another name, or add --replace")
        out.write_bytes(data)
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    print(f"wrote {out}: {len(plates)} plates" + (f", the first {kept} kept from {args.keep}" if kept else ""))
    return 0


async def _nokov_listen(args: argparse.Namespace) -> None:
    from .nokov import TriggerListener

    async with TriggerListener(port=args.port) as listener:
        print(f"READY listening for XINGYING on UDP {listener.port}", flush=True)
        async for message, arrival, address in listener:
            fields = ", ".join(f"{k}={v!r}" for k, v in message.fields.items())
            print(f"{arrival:.3f} {address[0]} Capture{message.kind.title()} {fields}"
                  + (f" RESULT={message.result!r}" if message.result else "")
                  + (f" [{'; '.join(message.warnings)}]" if message.warnings else ""), flush=True)


def _configuration(path: str) -> dict[str, dict[str, object]]:
    from .files import read_studio_configuration

    found = read_studio_configuration(path)
    if not found:
        raise OSError(f"{path} has no plates in it (a Studio -configuration.csv with a [Platforms] section is expected)")
    return found


async def _nokov_record(args: argparse.Namespace) -> None:
    from .client import FdtClient
    from .nokov import TriggerListener, record_takes

    configuration = _configuration(args.configuration) if args.configuration else None
    if args.serial:
        from .serial_transport import SerialTransport

        transport = SerialTransport(args.serial)
    else:
        from .tcp_transport import TcpTransport

        host, _, port = args.tcp.rpartition(":")
        transport = TcpTransport(host or "127.0.0.1", int(port))
    bridge = None
    async with FdtClient(transport) as fdt:
        version = await fdt.get_firmware_version()
        await fdt.set_rate(args.rate)
        if args.lsl:
            from .lsl import LslBridge

            bridge = LslBridge(args.rate, device=args.device, firmware=version.stm32FW)
        async with TriggerListener(port=args.trigger_port) as listener:
            await fdt.start_stream()
            print(f"READY FDT {version.stm32FW} streaming at {args.rate} frames/s per plate; waiting for XINGYING on "
                  f"UDP {listener.port}; takes go to {args.out}", flush=True)
            try:
                await record_takes(fdt.samples(), args.rate, args.out, listener, fmt=args.format, configuration=configuration,
                                   preroll_s=args.preroll,
                                   max_take_s=args.max_take, on_item=bridge.push if bridge else None,
                                   on_trigger=(lambda m: bridge.mark(f"NOKOV Capture{m.kind.title()} {m.name}"))
                                   if bridge else None, log=lambda text: print(text, flush=True))
            finally:
                if bridge is not None:
                    bridge.close()
                await fdt.stop_stream()


def _nokov_sdk(args: argparse.Namespace) -> int:
    import time

    from .nokov_sdk import (NokovAnalogFrame, NokovClient, NokovForcePlates, NokovFrame, NokovMessage, NokovNotice,
                            NokovSdkError, check_library)

    try:
        if args.command == "nokov-sdk-check":
            library = check_library(args.library)
            print(f"{library.path}: version {library.version}"
                  + ("" if library.known_version else " (not a build this module was checked against)"))
            print(f"layout: every field of a test frame read back ({library.frame_layout} frame)" if library.layout_ok
                  else "layout differs from NOKOV's NokovSDKTypes.h as this SDK declares it:\n  "
                  + "\n  ".join(library.layout_problems))
            print("analog channels per sub-frame: " + ("yes" if library.analog_channels else "not exported")
                  + "; notifications: " + ("yes" if library.notifications else "not exported"))
            return 0 if library.layout_ok else 1
        with NokovClient(args.server, library=args.library, wait_force_plates_ms=args.wait_force_plates) as nokov:
            assert nokov.library is not None
            print(f"library {nokov.library.version} ({nokov.library.frame_layout} frame); server {nokov.server}")
            if nokov.descriptions is not None:
                if nokov.descriptions.frame_rate is not None:
                    print(f"frame rate: {nokov.descriptions.frame_rate} Hz")
                for plate in nokov.descriptions.force_plates:
                    print(f"force plate {plate.id}: type {plate.plate_type}, {plate.width:g} x {plate.length:g}, "
                          f"channels {', '.join(plate.channel_names) or '-'}"
                          + (" (raw voltages)" if plate.channel_data_type == 1 else ""))
                print("rigid bodies:", ", ".join(body.name for body in nokov.descriptions.rigid_bodies) or "-")
                print("marker sets:", ", ".join(item.name for item in nokov.descriptions.marker_sets) or "-")
            if nokov.force_plate_init is not None:
                print(f"WaitForForcePlateInit returned {nokov.force_plate_init}")
            begin = last = time.monotonic()
            frames = plates = analog = 0
            latest: NokovForcePlates | None = None
            latest_frame: NokovFrame | None = None
            latest_analog: NokovAnalogFrame | None = None
            try:
                for item in nokov.items():
                    if isinstance(item, NokovFrame):
                        frames, latest_frame = frames + 1, item
                    elif isinstance(item, NokovForcePlates):
                        plates, latest = plates + 1, item
                    elif isinstance(item, NokovAnalogFrame):
                        analog, latest_analog = analog + 1, item
                    elif isinstance(item, NokovNotice):
                        print(f"XINGYING: notice {item.kind}, action {item.action}, parameters {item.params}"
                              + (f": {item.text}" if item.text else ""))
                    elif isinstance(item, NokovMessage):
                        print(f"library: {item.text.strip()}")
                    now = time.monotonic()
                    if now - last >= 1.0:
                        line = f"{now - begin:6.1f} s  frames {frames}/s  force plates {plates}/s"
                        if latest_analog is not None:
                            line += (f"  analog frames {analog}/s ({len(latest_analog.channels)} channels x "
                                     f"{latest_analog.subframes} sub-frames)")
                        if latest_frame is not None:
                            line += (f"  markers {len(latest_frame.labeled_markers)}  rigid bodies "
                                     f"{len(latest_frame.rigid_bodies)}")
                        if latest is not None:
                            line += "  " + "  ".join(f"plate {p.index}: F=({p.force[0]:.1f}, {p.force[1]:.1f}, "
                                                     f"{p.force[2]:.1f}) at ({p.point[0]:.1f}, {p.point[1]:.1f})"
                                                     for p in latest.plates)
                        print(line, flush=True)
                        frames = plates = analog = 0
                        last = now
                    if args.seconds and now - begin >= args.seconds:
                        break
            except KeyboardInterrupt:
                pass
        if nokov.dropped and any(nokov.dropped.values()):
            print(f"dropped because the queue was full: {nokov.dropped}")
        return 0
    except NokovSdkError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


def _relay(args: argparse.Namespace) -> int:
    from .relay import serve_relay

    def said(url: str) -> None:
        print(f"READY {url}", flush=True)

    try:
        asyncio.run(serve_relay(port=args.port, allow_origins=args.allow_origin, device=args.device,
                                latency_s=args.latency_ms / 1000, ready=said, log=lambda text: print(text, flush=True)))
    except KeyboardInterrupt:
        return 0
    return 0


def pulse_driver(period_s: float, width_s: float = 0.005) -> Callable[[VirtualFdt, float], None]:
    """Drive SYNC IN with a width_s pulse at every multiple of period_s on the host clock. Each edge is given its
    exact time, also when the event loop wakes late (asyncio sleeps about 15 ms instead of 1 ms on some Windows
    systems), so no pulse is lost and every event carries the time of its edge."""
    last: list[float | None] = [None]

    def tick(fdt: VirtualFdt, now: float) -> None:
        start = last[0]
        last[0] = now
        if start is None:
            fdt.sync_in(1 if now % period_s < width_s else 0, now)
            return
        edges = []
        k = math.floor(start / period_s)
        while k * period_s <= now:
            rise = k * period_s
            for at, level in ((rise, 1), (rise + width_s, 0)):
                if start < at <= now:
                    edges.append((at, level))
            k += 1
        for at, level in sorted(edges):
            fdt.sync_in(level, at)

    return tick


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "merge-c3d":
        return _merge_c3d(args)
    if args.command == "lsl-relay":
        return _relay(args)
    if args.command.startswith("nokov-"):
        return _nokov(args)
    signal = StudioReplay(args.replay, keep_gaps=not args.fill_gaps) if args.replay else Synthetic(args.signal, args.bodyweight)
    if not args.replay:
        signal.plates = tuple(range(1, args.plates + 1))
    hold_at, hold_for = args.hold or (-1.0, 0.0)
    faults = Faults(drop_every=args.drop_every, hold_at_s=hold_at, hold_s=hold_for, clock_ppm=args.clock_ppm, scale=args.scale)
    plates = tuple(plate for plate in signal.plates if plate <= args.plates)

    def make() -> VirtualFdt:
        import time

        fdt = VirtualFdt(args.profile, signal, faults, now=time.monotonic(), plates=plates)
        fdt.asleep = args.asleep
        return fdt

    tick = None
    if args.sync_pulse_s > 0:
        tick = pulse_driver(args.sync_pulse_s)

    def said(*where: object) -> None:
        print("READY " + ":".join(str(part) for part in where), flush=True)

    try:
        if args.tcp is not None:
            asyncio.run(serve_tcp(make, args.host, args.tcp, ready=said, on_tick=tick))
        elif args.serial is not None:
            asyncio.run(serve_serial(make, args.serial, ready=said, on_tick=tick))
        else:
            asyncio.run(serve_pty(make, args.pty, ready=said, on_tick=tick))
    except KeyboardInterrupt:
        return 0
    except (OSError, RuntimeError) as error:  # no pyserial, no such port, the TCP port taken, ...
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
