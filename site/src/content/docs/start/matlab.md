---
title: MATLAB in 5 minutes
description: Use the SDK's MATLAB toolbox to read Movetrics Studio exports, stream live data from an FDT or the simulator, fetch Movetrics Cloud results and write OpenSim files.
---

Read force data in MATLAB from three places: files exported by Movetrics Studio, the live stream from an FDT (Force Data Terminal, the box the plates plug into), and results from the Movetrics Cloud. Use the sections you need.

**You need:**

- The `matlab` folder from the SDK.
- For the live stream: MATLAB R2019b or later (it uses `serialport`), and an FDT or the simulator.
- For Cloud results: MATLAB R2016b or later, and a Movetrics Cloud access token.
- For a Studio export: the exported CSV file.

## 1. Add the toolbox to the path

Copy the folder `matlab` from the [SDK](https://github.com/movetrics/sdk/tree/main/matlab) and add it to the path:

```matlab
addpath('/path/to/sdk/matlab')
```

## 2. Read a Studio export

```matlab
rec = movetrics.readStudioCsv('2026-10-14 exam-channels.csv');
plot(rec.time_s, rec.columns.p1_ForceZ); xlabel('s'); ylabel('N')
rec.gaps          % [row, start_s, length_s] for every hole; never hidden
```

**You should see:** a plot of the vertical force of plate 1 over time, and `rec.gaps`, one row per stretch of missing samples (row, start time in s, length in s). Gaps are never hidden.

## 3. Read the live stream

:::caution
Keep the plates empty when you start the stream: at the first START after the FDT is switched on or reset, it zeroes the plates, and a load on a plate then becomes its zero.
:::

Close Movetrics Studio first: only one program can use the FDT's port at a time.

```matlab
fdt = movetrics.Fdt('COM3');      % macOS: '/dev/tty.usbserial-XXXX'
fdt.setRate(2000);
fdt.start();
pause(5);
d = fdt.read();                   % everything since the last read: t, fx ... mz, cop_x, cop_y per plate
fdt.stop();
```

**You should see:** `d` holds the samples since the last read: `t`, `fx` to `mz`, `cop_x` and `cop_y` for each plate.

No FDT? Run the simulator in a terminal with `movetrics-fdt simulate --pty /tmp/fdt` and open `movetrics.Fdt('/tmp/fdt')` (macOS and Linux). To install the simulator, see [Build without an FDT](../simulator/).

## 4. Fetch Cloud results

This needs an access token from Movetrics Cloud (**Account → Access tokens → New token**) in the environment variable `MOVETRICS_TOKEN`. Never write the token into the script.

```matlab
cloud = movetrics.Cloud(getenv('MOVETRICS_TOKEN'));
results = cloud.results('metric_id', 'jump_height_flight_time');
```

## 5. Write an OpenSim file

`movetrics.writeMot(...)` writes OpenSim external loads; see [OpenSim and Pose2Sim](../opensim/).

**Tested on:** GNU Octave 8 with the simulator and the real Studio exports of 10 and 14 Oct 2026. The toolbox is plain MATLAB code; in MATLAB itself not yet measured. To check your installation, run `matlab/tests/run_tests.m` (in a copy of the SDK repository named `sdk`): it needs no FDT and tells you within a minute.

## Where to go next

- [Names, units and axes](../../concepts/units-and-axes/)
- [Record with EMG and cameras](../emg-and-cameras/): publish the live stream to Lab Streaming Layer from MATLAB.
- [OpenSim and Pose2Sim](../opensim/)
