# Contributing

This repository holds the host SDK (software development kit) for the Movetrics Force Data Terminal (FDT), the box the force plates connect to. The host is the computer or phone that talks to the FDT. The repository contains the host protocol, the Python, TypeScript, MATLAB and C++ clients, the simulator (a program that behaves like an FDT), the byte test vectors (input bytes and expected values) and the documentation. Device firmware, bootloader and signing code are not here.

## Before you open a pull request

- Open an issue first if you want to change the frame format, the command codes, the timing or the data stream. Movetrics Studio and the Movetrics apps rely on them.
- Put one change in behaviour in one pull request, with a test for it.
- Use LF line endings in every file.
- In the pull request description, say what a reader sees before and after the change.

## Tests that must pass

Run all four test suites from the repository root before you open the pull request. Continuous integration (automatic tests on GitHub) runs them on every push to `main` and every pull request (`.github/workflows/ci.yml`).

```sh
(cd python && python3 -m unittest discover -s tests -t . -v)
(cd ts && npm ci && npm test && npm run typecheck && npm run build)
(cd matlab && octave --no-gui --no-window-system --eval "run('tests/run_tests.m')")
(cmake -S cpp -B cpp/build -DMOVETRICS_FDT_WERROR=ON && cmake --build cpp/build && cd cpp/build && ctest --output-on-failure)
```

What you need:

- Python client: Python 3.10 or later.
- TypeScript client: Node 22.18 or later.
- MATLAB toolbox: GNU Octave, which the tests run in. The toolbox is plain MATLAB code, and a run of the tests in MATLAB is welcome.
- C++ client: CMake 3.16 or later and a C++17 compiler. Its end-to-end test runs the Python simulator; CMake leaves that test out when it finds no Python 3.10.

## Byte vectors

The files in `vectors/` are generated, so do not edit them by hand. To change a vector, change the program that generates it and regenerate the files.

The byte vectors are generated from the firmware, which is not in this repository. To change one, open an issue that describes the change and the expected bytes, and a maintainer regenerates the files.

## Claims in the documentation

For every claim, say what was run:

- For a result from a real device, name the device, the firmware version and the command or capture (a recording of the bytes).
- For a fact read from the firmware source, label it as read from the code, not as seen on a device.
- For a result from a simulator, label it as simulated.

## Sign-off (DCO)

Sign off each commit with `git commit -s`. This adds a `Signed-off-by:` line, which means you accept the Developer Certificate of Origin (https://developercertificate.org): you have the right to contribute the code.

## Licence

Contributions are accepted under the Apache License, Version 2.0 (see `LICENSE`).

## Security

Report security problems privately, as described in `SECURITY.md`.
