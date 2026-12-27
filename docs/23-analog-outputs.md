# 23. Analog outputs

Read each plate's forces, moments and centre of pressure as ±10 V voltages: scale, signs, limits, delay and firmware.

Source: Nur Engineering, *Movetrics FDT analog outputs: scale per channel*, 27 October 2026, for FDT firmware 1.2.8.22, checked against the firmware source. Machine-readable: `contracts/analog-outputs.v1.json`; in Python, `movetrics_fdt.analog`.

The FDT (Force Data Terminal) is the Movetrics unit that the force plates connect to. An FDT with the analog interface board puts each plate's forces, moments and centre of pressure (CoP, the point on the plate where the total force acts) on sixteen ±10 V outputs, A1 to A16. Use these outputs with systems that record voltages: an EMG amplifier's auxiliary inputs, a data acquisition (DAQ) card, or a motion capture system's analog board. For NOKOV's XINGYING, which reads analog plates through an NI DAQ, [chapter 24](24-nokov.md) gives the wiring and calibration matrix.

## 23.1 Scale

0 V means zero load. To get a value, multiply the voltage by the units per volt in the table: value = volts × units per V. Plate 1 uses outputs A1 to A8, and plate 2 uses A9 to A16.

| Plate 1 | Plate 2 | Signal | Full scale at ±10 V | mV per unit | Units per V |
|---|---|---|---:|---:|---:|
| A1 | A9 | Fz | ±8,000 N | 1.25 | 800 |
| A2 | A10 | Fx | ±2,000 N | 5.00 | 200 |
| A3 | A11 | Fy | ±2,000 N | 5.00 | 200 |
| A4 | A12 | Mz | ±720 N·m | 13.89 | 72 |
| A5 | A13 | Mx | ±720 N·m | 13.89 | 72 |
| A6 | A14 | My | ±720 N·m | 13.89 | 72 |
| A7 | A15 | CoP x | ±15 cm | 666.7 | 1.5 |
| A8 | A16 | CoP y | ±30 cm | 333.3 | 3 |

On an F1-3D S plate, which has one Fx and one Fy load cell, Mz (A4, A12) is not measured. The FDT derives it as 0.02 m × Fx, as it does for the digital `mz`. A twin-pad F1-3D plate measures Mz.

## 23.2 Signs

Fz is positive for a load pressing on the plate. The other channels have the same sign as the same value in the FDT's digital stream (the wire signs of [chapter 05](05-measurement-stream.md)).

Movetrics Studio, and therefore the shared vocabulary ([chapter 19](19-vocabulary-and-units.md)), shows Fy and Mx with the opposite sign. So **A3, A5, A11 and A13 are the reverse of `fy` and `mx`**. `movetrics_fdt.analog.to_vocabulary()` flips them.

**CoP x of an F1-3D (A7, A15) comes out with the wrong sign**: the output is positive when the load stands left of the middle, where `cop_x` is negative (code: firmware up to 1.2.8.32). `to_vocabulary()` turns it back. For an F1-3D S, whose output is right, pass `cop_x_mirrored=False`. CoP y needs no change.

Before you rely on the CoP outputs, check them once with a known off-centre load. Alternatively, compute the CoP from the forces and moments, which also gives a finer result (section 23.3).

## 23.3 What the voltages can and cannot give you

- **Resolution.** The outputs are made from the whole numbers in the FDT's stream (N, N·m, cm), so they move in steps of one unit: 1.25 mV for Fz, 5 mV for Fx and Fy, 13.9 mV for a moment, and **1 cm for the centre of pressure**. For CoP at millimetre level, compute it from the forces and moments (`plate_cop`, [chapter 19](19-vocabulary-and-units.md)) or use the digital stream.
- **CoP threshold.** The CoP outputs read 0 V while Fz is below 30 N. The digital vocabulary uses a threshold of 50 N.
- **Clipping.** A value past full scale stays at the end of the range; it does not wrap. On the measured unit, +10 V was reached at 99.4 % of full scale (about 7,950 N Fz) because of its zero offset. Treat anything within 1 % of ±10 V as clipped (`analog.clipped()`).
- **Update rate.** Start your recorder after the FDT is streaming, not before. The outputs change only while the FDT streams (after START from Studio, the app or any other host, meaning a computer or phone that talks to the FDT). They sit at 0 V after power-up and hold the last value after STOP. Each plate is updated at most 500 times per second: every frame at 500 frames/s, every second frame at 1,000 frames/s ([chapter 05, section 4.10](05-measurement-stream.md)). Sampling the outputs faster does not add information.
- **Filtering and delay.** The outputs carry the same filtered values as the digital stream (the FDT's low-pass filter, 50 Hz by default, set by the host), followed by a first-order low-pass filter at about 220 Hz in the output stage. A force reaches the outputs about 16 to 19 ms after it happened at Studio's settings. Section 23.4 gives the parts of that delay, which of them a sync edge can correct, how to measure the delay on your setup, and what changes next.
- **Zero.** 0 V stands for the load on the plate when the FDT last zeroed it: at power-up, at reset or on the Zero command. There is no separate analog zero.
  - **Keep the plates empty while Studio starts a test.** Movetrics Studio restarts the FDT when a test starts and waits about 3 s before it streams (measured, October 2026). During that time the outputs read 0 V and the FDT takes its zero.
  - Compare analog data only between sessions that used the same stream rate and filter, because both set how often and how smoothly the outputs move. Studio uses the FDT's defaults (1,000 frames/s and 50 Hz on firmware 1.2.8.5 and later).
- **Sleep.** After the last host command the FDT switches the pads (the sensor boards inside the plates) off and sleeps: after 5 minutes on firmware 1.2.8.9 and later, after 10 minutes on earlier firmware ([chapter 03, section 3.9](03-host-link-framing.md)). A host can set another time with KEEP_ALIVE. The FDT never sleeps while it streams.

## 23.4 Timing: delay, filters and sync

An analog output shows each force a little after it happened. The delay has four parts. All four are computed from the firmware code and the parts of the output stage; the whole delay has not yet been measured on an FDT.

| Part | What causes it | How long |
|---|---|---|
| Frame latency | The FDT computes a frame only once the plate's samples around the frame's time have arrived ([chapter 05, section 4.8](05-measurement-stream.md)) | 10.4 ms at 743 frames/s and more (Studio's 1,000 included), 12.4 ms from 372, 14.5 ms below |
| Output updates | Each plate's outputs are written at most 500 times per second and hold their value in between ([chapter 05, section 4.10](05-measurement-stream.md)) | 0 to 2 ms at 500, 1,000 and 2,000 frames/s, different for every update |
| Low-pass filter, while it is on | The FDT's second-order Butterworth low-pass delays the force by an amount that depends on frequency | At the 50 Hz default, about 4.5 ms for slow changes and up to 5.4 ms around 30 to 40 Hz; none with the filter off |
| Output stage | A first-order low-pass of 33 kΩ and 22 nF, about 220 Hz (from the schematic) | About 0.7 ms |

At Studio's settings (1,000 frames/s, 50 Hz), a force therefore reaches the outputs about 16 to 19 ms after it happened. With the low-pass off, the delay is about 11 to 13 ms at 1,000 frames/s and 13 to 15 ms at 500 frames/s.

**What a trigger corrects on the analog outputs today.** In a lab with its own recording system, that system is normally the source of the sync, not the FDT: it sends a trigger (a sync pulse), and the FDT receives it on its sync input, SYNC IN. Today the trigger does not travel with the analog forces. The FDT's sync output, SYNC OUT, copies SYNC IN within microseconds, and nothing of SYNC IN reaches the analog outputs. So the trigger marks when the recording started, on your system's own clock, but it says nothing about the delay inside the force channels. If you line the recording up on the trigger, the forces still sit 11 to 19 ms late against your system's other signals.

**What to do today.**

- **For millisecond timing, use the digital stream.** The FDT stamps every frame, and on firmware with the sync jack also every SYNC IN edge, on one clock, so the delivery delay drops out ([chapter 22](22-lsl-and-sync.md)). Record with the low-pass off and filter afterwards with a zero-lag filter.
- **With the analog outputs, measure the delay once on your setup and subtract it.** Keep the stream rate and the filter the same for the measurement and for every recording, because both change the delay. A tap test measures it:
  1. Fit a rod with a switch that closes on contact (or with an accelerometer), and wire it to an input of the same recording system that records the outputs.
  2. Strike the plate with the rod, about ten times.
  3. For each tap, read the time from the switch edge to the onset of the force.
- **Turn the low-pass off for timing work.** The outputs follow the host's filter setting, so a host that streams with the filter off gets unfiltered outputs today. Stream at 500 frames/s for that (`set_rate(500, 0)` in Python before `start_stream()`): every frame then updates the outputs. At higher rates the outputs take only every second or fourth frame, and without the low-pass, fast content between two updates can fold into the signal (aliasing). Movetrics Studio streams at 1,000 frames/s with the 50 Hz default.

**What changes next (planned).** Two firmware changes are planned for FDTs with analog outputs. This chapter will give the wiring and the measured numbers when the firmware has them.

- **Analog outputs without the low-pass.** The outputs will carry the values from before the FDT's low-pass filter, whatever filter a host sets for the digital stream. Your recording system then applies the filter you choose. The fixed parts of the signal chain stay: the plate's electronics, the step that puts the plate's samples on the frame grid (evenly spaced frame times), the band limit that the outputs' update rate needs, and the output stage.
- **The trigger in the output data.** The FDT will send the SYNC IN level of each frame out together with that frame's analog values, so the trigger edge passes through the same delay as the forces. Your system then sees the edge exactly as late as the forces. Line the recording up on that edge, or compare it with your own copy of the trigger, and the delay drops out, whatever it is.

Together, the two changes remove the delay that comes after the point where the trigger joins the force data: the frame latency, the output stage when the edge passes through it, and the recording system's own inputs when it records the edge the way it records the forces. The output updates still leave up to one update period, 2 ms at 500 updates per second. A trigger cannot remove what happens before that point: a filter's delay, which depends on frequency, and the small fixed delay of the plate's electronics, which a tap test measures. That is why the two changes belong together.

## 23.5 Electrical

The outputs come from a 16-bit DAC (digital-to-analog converter) with 0.305 mV per code. Each output has a 50 Ω series resistor: connect a load of 10 kΩ or more to keep the voltage divider error under 0.5 %. Resistors of 4.7 kΩ and 33 kΩ with 1 % tolerance set the gain, so the gain can be off by up to ±1.8 % in the worst case.

On the measured unit, a meter agreed with the digital values within 1 % at 164 N Fz and 24.6 N·m Mx, and zero read close to 0 mV on all outputs (27 October 2026, plates empty).

**Zero offset is per unit.** Before you use the data, record a few seconds with the plates empty and the stream running, and subtract each channel's mean. At 1.25 mV per N, 58 mV is 46 N of Fz.

The reason: the outputs of the measured unit read about 58 mV low at rest, and firmware 1.2.8.22 adds +190 codes (+58 mV) to every output to cancel that. The value was measured on that one board and is compiled into the firmware, so another FDT can read tens of mV off zero at rest, up or down. Each output stage can also add an offset of its own of up to about 24 mV (inferred from the parts, not measured).

## 23.6 Firmware

Before you rely on the moment channels, ask the FDT for its firmware version (GET_FW_VERSION). **Before 1.2.8.21**, which includes the released 1.2.8.2, the moment outputs of a double plate were 100 times too large (full scale 7.2 N·m), and values past full scale wrapped around to the other sign.

- The scale, channel order and clipping described here hold for firmware 1.2.8.21 and later with analog outputs (code, read in the 1.2.8.22 source on 28 Oct 2026; the maker's sheet names 1.2.8.22, the firmware it was measured on).
- Firmware 1.2.8.22 adds the zero trim of section 23.5, which fits one unit only.
- The command ANALOG_ENABLE (0x34) switches the outputs on or off ([chapter 04](04-host-commands.md)). They are on by default.
- The digital-only FDT variant has no analog board.

How this chapter was checked: against the hardware maker's document, and on one unit metered against the digital values (measured, 27 October 2026). `movetrics_fdt.analog` applies this scale, and its tests check it against the contract file.
