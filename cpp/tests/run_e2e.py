"""End to end: the C++ client against the SDK's simulator. CTest runs it as the e2e_simulator test:

    python -I run_e2e.py --e2e PATH/fdt_test_e2e --python-dir PATH/python [--sample PATH/fdt_sample_client]

For each scenario it starts `python -m movetrics_fdt simulate` on a free TCP port (and, on Linux and macOS, on a
pseudo-terminal for the serial link), runs the C++ program against it and stops the simulator. Standard library
only; the simulator needs nothing beyond Python 3.10.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import time

SCENARIOS = (
    ("basic", ["--profile", "1.2.8.20"]),
    ("sync", ["--profile", "sync", "--sync-pulse-s", "0.5"]),
    ("drops", ["--profile", "1.2.8.20", "--drop-every", "101"]),
    ("four", ["--profile", "1.2.8.20", "--plates", "4"]),
)


def start_simulator(python_dir: str, where: list[str], extra: list[str]) -> tuple[subprocess.Popen[str], str]:
    """Start the simulator and return it with the address from its READY line."""
    command = [sys.executable, "-m", "movetrics_fdt", "simulate", *where, *extra]
    process = subprocess.Popen(command, cwd=python_dir, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    assert process.stdout is not None
    line = process.stdout.readline().strip()
    if not line.startswith("READY "):
        process.kill()
        rest = process.stdout.read()
        raise RuntimeError(f"the simulator did not start: {line} {rest}")
    return process, line[len("READY "):]


def stop(process: subprocess.Popen[str]) -> None:
    process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()


def run(command: list[str], label: str) -> tuple[bool, str]:
    started = time.monotonic()
    result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=120)
    output = result.stdout.strip()
    print(f"--- {label} ({time.monotonic() - started:.1f} s, exit {result.returncode})")
    print(output)
    return result.returncode == 0, output


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--e2e", required=True, help="the fdt_test_e2e program")
    parser.add_argument("--python-dir", required=True, help="the SDK's python/ folder")
    parser.add_argument("--sample", help="the fdt_sample_client program, run once against the simulator")
    args = parser.parse_args()

    failed: list[str] = []
    for scenario, extra in SCENARIOS:
        process, where = start_simulator(args.python_dir, ["--tcp", "0"], extra)
        try:
            ok, _ = run([args.e2e, "tcp:" + where, scenario], f"{scenario} over TCP ({' '.join(extra)})")
        finally:
            stop(process)
        if not ok:
            failed.append(scenario)

    if args.sample:
        process, where = start_simulator(args.python_dir, ["--tcp", "0"], [])
        try:
            ok, output = run([args.sample, "tcp:" + where, "--seconds", "1", "--print-ms", "250"], "sample client")
        finally:
            stop(process)
        if not ok or "stopped:" not in output or " 0 gaps" not in output:
            failed.append("sample")

    if hasattr(os, "openpty"):
        with tempfile.TemporaryDirectory() as folder:
            link = os.path.join(folder, "fdt")
            process, where = start_simulator(args.python_dir, ["--pty", link], [])
            try:
                ok, _ = run([args.e2e, where, "serial"], "serial over a pseudo-terminal")
            finally:
                stop(process)
            if not ok:
                failed.append("serial")
    else:
        print("--- serial: skipped (no pseudo-terminals on this system; the TCP scenarios cover the client)")

    print("e2e:", "all scenarios passed" if not failed else "FAILED: " + ", ".join(failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
