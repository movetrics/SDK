---
title: Build without an FDT
description: Run the movetrics-fdt simulator, a virtual FDT that speaks the real protocol over TCP, a pseudo-terminal or a serial port, to develop and test without hardware. Install, options, test signals, fault injection.
---

Develop and test your program without any hardware. The SDK's simulator is a virtual FDT (Force Data Terminal, the box the plates plug into): it speaks the same protocol, so your program reads from it as it would from a real one.

**You need:** Python 3.10 or later. No FDT.

## 1. Install

```sh
pip install "movetrics-fdt[serial] @ git+https://github.com/movetrics/sdk#subdirectory=python"
```

The `serial` extra installs pyserial, which `--serial` needs.

## 2. Start the simulator

Pick the line that matches how your program connects:

```sh
movetrics-fdt simulate --tcp 7800                       # 127.0.0.1:7800
movetrics-fdt simulate --pty /tmp/fdt                   # a serial-like device (macOS, Linux)
movetrics-fdt simulate --serial COM11                   # a COM port: one end of a virtual pair (Windows)
movetrics-fdt simulate --tcp 7800 --plates 4            # four plates instead of two
movetrics-fdt simulate --tcp 7800 --replay exam-channels.csv   # replay a Studio export, gaps included
```

- `--tcp` is the simplest: your program opens a network connection to `127.0.0.1:7800`.
- `--pty` makes a pseudo-terminal, a software stand-in for a serial port, at the path you give.
- `--serial` uses a real or virtual COM port. On Windows, a virtual COM pair such as com0com joins two ports, for example `COM10` and `COM11`. The simulator holds `COM11`, your program opens `COM10` exactly as it opens an FDT's port, so its serial code runs too.

**You should see:** a line that starts with `READY`, followed by where it is listening. Leave the simulator running.

## 3. Connect your program

Point your program at the address or port above. Python, C++ and MATLAB steps are in [Python in 5 minutes](../python/), [C++ in 5 minutes](../cpp/) and [MATLAB in 5 minutes](../matlab/).

## What the simulator does like an FDT

Your program cannot tell it from an FDT on the byte level: the same frames and checksums, the same pacing and the same refusals. Like an FDT, it goes to sleep after 5 minutes without a command, and the plates then take 4.6 s to wake up. It behaves like an FDT with firmware 1.2.8.20 unless you choose another with `--profile`. To test sync modes, use `--profile sync`.

It can also misbehave on purpose so you can test your error handling: drop frames, stall, drift its clock, overload the plates.

## The jumping person

With `--signal cmj`, a virtual person of 750 N jumps every 6 seconds (cmj means countermovement jump, a jump with a quick dip first). This is what your program receives, both plates added:

![The simulated jump: standing at 750 N, a dip, a push-off to about 1,800 N, 0.45 s in the air, a landing spike](/diagrams/cmj.svg)

Full options: [the simulator reference](../../reference/20-simulator/).

## Switch to real plates

The simulator does what the firmware is documented to do. When your program works on it, plug in the FDT, change the one line that names the connection, and run the same program on real plates.

## Where to go next

- [Python in 5 minutes](../python/)
- [Time, gaps and sync](../../concepts/time-and-sync/)
- [Why you can trust it](../../concepts/tested/)
