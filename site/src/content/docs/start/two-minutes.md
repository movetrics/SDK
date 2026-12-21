---
title: The SDK in two minutes
description: Plain-language overview of the Movetrics SDK - what the plates and the FDT measure, what the SDK does with the data, why it is open, which page to open for each goal, how far it is tested and what it costs. Start here if you are new or not technical.
---

This page explains what the Movetrics SDK is, what you can do with it on the first day, and which page to open next. You need no technical background and no hardware to read it.

## What the parts are

A Movetrics force plate measures how a person pushes on the ground. Up to 2,000 times a second, each plate reports the force in three directions and the twisting moments around three axes. From those six numbers, the SDK computes the centre of pressure: the point under the feet where the push is centred.

The FDT (Force Data Terminal) is the small box that the plates plug into. It sends the measurements, as a continuous stream, to a computer or a phone over USB or Bluetooth. Recordings made with Movetrics Studio (the desktop recording program) or the Movetrics app can be uploaded to the Movetrics Cloud, the online service that stores them and calculates results.

**The SDK (software development kit) is the free, open toolkit that gets this data into whatever a clinic, a team or a lab already uses**: a spreadsheet, Python, MATLAB, motion-capture and EMG (muscle activity) systems, OpenSim, its own app, or an AI assistant. It is published under the Apache 2.0 licence, so anyone may use it, change it and ship it in their own product, including commercially.

![Where the SDK sits: plates feed the FDT; live data reaches the SDK over USB-C or Bluetooth, recordings go through Studio or the app to Movetrics Cloud, analog voltages come back through the SDK](/diagrams/data-path.svg)

## Why it is open

Most force plates are closed systems: the data leaves through the maker's software, in the maker's format, on the maker's schedule. That is a reason labs hesitate to buy, and a reason integrators (companies that build plates into larger systems) work around a plate instead of with it.

Opening the connection changes three things:

- **Buyers stop asking "can we get the data out?"** The answer is a link to this page.
- **Partners integrate without waiting for us.** An EMG maker, a camera system or a university can connect the plates in an afternoon, with test data that proves they got it right.
- **Our own products get better.** The Cloud and the Android app are moving onto the same names, units and test data as everyone else, so a mistake shows up in one shared test, not in a customer's data.

What stays Movetrics': the analysis engine that turns force into jump heights, balance scores and reports, and the Cloud that runs it. The SDK opens the raw measurement and the file formats. It can read engine results from the Cloud, with the method and version that produced each number, but it does not contain the engine.

## What a team can do on day one

Find the row that fits you and open the linked page.

| Who | What they get | Time to first data |
|---|---|---|
| Coach or clinician with Excel | Recordings and results refresh into a workbook with one click | about 5 minutes ([Excel](../excel/)) |
| Sports scientist with Python or MATLAB | A live stream or a recorded file as a table in SI units (seconds, newtons, newton-metres, metres) | about 5 minutes ([Python](../python/), [MATLAB](../matlab/)) |
| Engineer with a C++ program | Live forces from the FDT in a desktop program on Windows, Linux or macOS | about 5 minutes ([C++](../cpp/)) |
| Lab with EMG, EEG or cameras | The plates appear in LabRecorder (the recording program of Lab Streaming Layer) next to the other devices, with a sync signal for alignment | an hour ([EMG and cameras](../emg-and-cameras/)) |
| Biomechanist with OpenSim | C3D and OpenSim force files with the centre of pressure in the right place | minutes ([OpenSim](../opensim/)) |
| Developer building a product | A documented protocol, test data for every client, and a simulated FDT so work starts before hardware arrives | the same day, on the simulator ([Build with an AI assistant](../build-with-ai/)) |

Nobody needs an FDT to start. The SDK includes a simulator: a program that behaves like an FDT, with a virtual person jumping on the plates. A developer can build and test the whole application with it first and plug the real FDT in at the end. [Build without an FDT](../simulator/).

## How far it has been tested

The numbers that matter have been checked against references outside the SDK.

- The centre of pressure computed by the SDK agrees with Movetrics Studio's own figures to about a third of a millimetre on real recordings (measured).
- The SDK's Python client has streamed two plates from a real FDT at 2,000 samples per second each over USB without losing a sample, and over Bluetooth (measured).
- The Python, TypeScript, MATLAB and C++ versions run the same shared test data, each the parts it uses, and all four pass.

[Why you can trust it](../../concepts/tested/) lists every claim and what it rests on.

## What it costs

Nothing. No licence fee, and no account needed for the live stream or for files. The Cloud API (the way programs read data from the Movetrics Cloud) needs a Movetrics Cloud account and a personal access token, a password-like key that the user creates and can revoke.

## Where to go next

- [Build with an AI assistant](../build-with-ai/): paste one prompt and let an assistant build what you describe.
- [Python in 5 minutes](../python/): read your first second of force data.
- [Names, units and axes](../../concepts/units-and-axes/): what every number means.
