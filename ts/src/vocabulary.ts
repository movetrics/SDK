// The shared vocabulary: one set of names, units and frames for every Movetrics client, file and API.
// Contract: contracts/vocabulary.v1.json and docs/19-vocabulary-and-units.md. Port of
// python/movetrics_fdt/vocabulary.py, which it must match number for number.
//
// Field names are the contract's names (cop_x, start_t, end_t), not camelCase, so a record reads the
// same in every client. Each record has a kind field so that the union can be told apart.
//
// SampleConverter turns stream items into Samples, Events and Gaps. It drops the stamp-0 placeholders
// after START, unwraps the uint32 stamp, applies Studio's sign map (so a live sample carries the same
// numbers as the same sample in a Studio export) and reports every hole in the stream instead of hiding it.

import { eventName, type StreamItem } from './stream.ts';

export const TICKS_PER_SECOND = 10_000;
export const STAMP_MODULUS = 2 ** 32;
// Moment reference, 30 mm below the centre of the top surface (measured, docs/19 section 3).
export const MOMENT_REFERENCE_DEPTH_M = 0.03;
// Below this vertical force no centre of pressure is reported (Studio's CopForceThreshold).
export const COP_MIN_FZ_N = 50;
// Plate-frame value = sign * wire value: Studio's QuadrantTransform 4,3,2,1 negates Fy and Mx. From
// configuration; a check with one known off-centre load is still open (docs/19 section 2).
export const STREAM_SIGN = [1, -1, 1, -1, 1, 1] as const;
// Plate centres in the pair frame (Studio's comb_ frame), fitted on the 14 Oct 2026 export (residual 0.37 mm).
const PAIR_CENTRE_X_M: Readonly<Record<number, number>> = { 1: -0.175, 2: 0.175 };
// A step longer than this many nominal periods is a gap.
const GAP_FACTOR = 1.5;

// One plate at one instant, in SI units and the plate frame. cop_x and cop_y are NaN below COP_MIN_FZ_N.
export interface Sample {
  readonly kind: 'sample';
  readonly t: number;
  readonly plate: number;
  readonly fx: number;
  readonly fy: number;
  readonly fz: number;
  readonly mx: number;
  readonly my: number;
  readonly mz: number;
  readonly cop_x: number;
  readonly cop_y: number;
  readonly stamp: number;
  // The six wire integers in wire order: forceX, forceY, forceZ, momentX, momentY, momentZ.
  readonly raw: readonly [number, number, number, number, number, number];
}

// Something that happened at t: a sync edge, a trigger start, saturation (from the FDT), or a note (from
// the host). type and name follow the contract's "events" table.
export interface Event {
  readonly kind: 'event';
  // stamp / 10000 + offsetUs / 1e6 seconds: the edge time, not just the stamp tick.
  readonly t: number;
  readonly type: number;
  readonly name: string;
  // Sync input or output index, or the plate number for saturation.
  readonly source: number;
  readonly count: number;
  readonly detail: number;
  readonly stamp: number;
  // The edge lies this many microseconds after the start of tick stamp (already in t).
  readonly offset_us: number;
}

// A hole in one plate's stream: no sample between start_t and end_t, missing whole periods.
export interface Gap {
  readonly kind: 'gap';
  readonly plate: number;
  readonly start_t: number;
  readonly end_t: number;
  readonly missing: number;
}

export type VocabularyItem = Sample | Event | Gap;

export interface SampleConverterOptions {
  // Below this vertical force the centre of pressure is NaN. Default COP_MIN_FZ_N.
  readonly copMinFzN?: number;
}

// Centre of pressure (x, y) in m from the plate centre, plate frame. NaN below minFzN.
// x = (-my - d*fx) / fz, y = (-mx + d*fy) / fz with d = 0.030 m reproduces Studio's CoP columns to
// 0.28 mm rms on the 14 Oct 2026 export (measured, docs/19 section 3).
export function plateCop(
  fx: number,
  fy: number,
  fz: number,
  mx: number,
  my: number,
  minFzN: number = COP_MIN_FZ_N,
  depthM: number = MOMENT_REFERENCE_DEPTH_M,
): readonly [number, number] {
  // Written as "not >=" so that a NaN force gives NaN too.
  if (!(fz >= minFzN)) return [Number.NaN, Number.NaN];
  return [(-my - depthM * fx) / fz, (-mx + depthM * fy) / fz];
}

// Python's round() on a float: halves go to the even neighbour (round(2.5) = 2). Math.round would give 3.
// The gap count depends on it at exact halves, such as a step of 2.5 periods.
function roundHalfEven(value: number): number {
  const floor = Math.floor(value);
  const fraction = value - floor;
  if (fraction < 0.5) return floor;
  if (fraction > 0.5) return floor + 1;
  return floor % 2 === 0 ? floor : floor + 1;
}

// Converts stream items. One converter per stream: create a new one after each START, because the stamp
// restarts at 0. rateHz is the nominal frames per second per plate (setRate). When it is null the period is
// learnt as the smallest step seen per plate, which is right once two consecutive frames arrived without a hole.
export class SampleConverter {
  readonly #period: number | null;
  readonly #copMinFzN: number;
  readonly #last = new Map<number, number>();
  readonly #learnt = new Map<number, number>();
  #high = 0;
  #previousWire = 0;
  #placeholders = 0;
  // Every gap found so far, in order.
  readonly gaps: Gap[] = [];

  constructor(rateHz: number | null = null, options: SampleConverterOptions = {}) {
    this.#period = rateHz ? TICKS_PER_SECOND / rateHz : null;
    this.#copMinFzN = options.copMinFzN ?? COP_MIN_FZ_N;
  }

  // Stamp-0 frames counted and dropped (START sends two).
  get placeholders(): number {
    return this.#placeholders;
  }

  // Unwraps the uint32 stamp. A jump back by more than half the range is a wrap, not disorder.
  #unwrap(stamp: number): number {
    if (stamp < this.#previousWire && this.#previousWire - stamp > STAMP_MODULUS / 2) {
      this.#high += STAMP_MODULUS;
    }
    this.#previousWire = stamp;
    return this.#high + stamp;
  }

  // Converts one item. Returns nothing for a placeholder, and a Gap before the Sample after a hole.
  push(item: StreamItem): VocabularyItem[] {
    if (item.kind === 'event') {
      const stamp = this.#unwrap(item.event.timeStamp);
      return [
        {
          kind: 'event',
          t: stamp / TICKS_PER_SECOND + item.event.offsetUs / 1_000_000,
          type: item.event.eventType,
          name: eventName(item.event.eventType),
          source: item.event.source,
          count: item.event.count,
          detail: item.event.detail,
          stamp,
          offset_us: item.event.offsetUs,
        },
      ];
    }
    const frame = item.frame;
    if (frame.timeStamp === 0) {
      this.#placeholders++;
      return [];
    }
    const stamp = this.#unwrap(frame.timeStamp);
    const plate = frame.platformAddress;
    const out: VocabularyItem[] = [];
    const last = this.#last.get(plate);
    if (last !== undefined) {
      const step = stamp - last;
      if (step > 0 && this.#period === null) {
        this.#learnt.set(plate, Math.min(step, this.#learnt.get(plate) ?? step));
      }
      const period = this.#period ?? this.#learnt.get(plate) ?? null;
      if (period !== null && period > 0 && step > GAP_FACTOR * period) {
        const gap: Gap = {
          kind: 'gap',
          plate,
          start_t: last / TICKS_PER_SECOND,
          end_t: stamp / TICKS_PER_SECOND,
          missing: roundHalfEven(step / period) - 1,
        };
        this.gaps.push(gap);
        out.push(gap);
      }
    }
    this.#last.set(plate, stamp);

    // "+ 0" turns a signed zero into +0, as Python's float(0) does.
    const signed = (index: number, value: number): number => (STREAM_SIGN[index] ?? 1) * value + 0;
    const fx = signed(0, frame.forceX);
    const fy = signed(1, frame.forceY);
    const fz = signed(2, frame.forceZ);
    const mx = signed(3, frame.momentX);
    const my = signed(4, frame.momentY);
    const mz = signed(5, frame.momentZ);
    const [copX, copY] = plateCop(fx, fy, fz, mx, my, this.#copMinFzN);
    out.push({
      kind: 'sample',
      t: stamp / TICKS_PER_SECOND,
      plate,
      fx,
      fy,
      fz,
      mx,
      my,
      mz,
      cop_x: copX,
      cop_y: copY,
      stamp,
      raw: [frame.forceX, frame.forceY, frame.forceZ, frame.momentX, frame.momentY, frame.momentZ],
    });
    return out;
  }

  // Converts a sequence of items, in order.
  *convert(items: Iterable<StreamItem>): Generator<VocabularyItem> {
    for (const item of items) yield* this.push(item);
  }
}

// The combined wrench of the plates of one instant in the pair frame (the comb_ columns).
export interface CombinedWrench {
  readonly fx: number;
  readonly fy: number;
  readonly fz: number;
  readonly mx: number;
  readonly my: number;
  readonly mz: number;
  readonly cop_x: number;
  readonly cop_y: number;
}

// The plates of one instant as one plate in the pair frame: forces add, moments move to the pair origin
// (M + r x F with r = (cx, cy, 0)). The combined CoP
// follows from the combined wrench like a plate's, so a lightly loaded plate still counts.
// M + r x F holds in the FDT's own signs, where its z part is Mz + cx * Fy. The vocabulary turns fy but not
// mz, as Studio's files do, so here the lever of fy counts the other way: up to 23 Dec 2026 it was added.
// Measured against the 14 Oct 2026 export: comb_mx and comb_my within 0.004 N*m rms. comb_mz differs from
// Studio's comb_MomentZ, which adds the lever (docs/19 section 3).
// centresM gives the middle of each plate as [x to the right, y to the back] in m from the origin you want; all plates must
// lie the same way round. Without it only plates 1 and 2 have a place: an F1-3D pair side by side, 0.35 m from middle to
// middle. An F1-3D S pair stands closer, and a plate 3 or 4 wherever the lab put it, so any other plate throws a
// RangeError instead of being summed as if it stood at the origin.
export function combine(samples: ReadonlyMap<number, Sample>, copMinFzN: number = COP_MIN_FZ_N,
  centresM?: ReadonlyMap<number, readonly [number, number]>): CombinedWrench {
  const centre = (plate: number): readonly [number, number] | undefined => {
    if (centresM) return centresM.get(plate);
    const x = PAIR_CENTRE_X_M[plate];
    return x === undefined ? undefined : [x, 0];
  };
  const outside = [...samples.keys()].filter((plate) => centre(plate) === undefined).sort((a, b) => a - b);
  if (outside.length > 0) {
    throw new RangeError(`combine() has no place for plate(s) ${outside.join(', ')}; give centresM (without it only plates 1 and 2 of Studio's comb_ frame are known)`);
  }
  let fx = 0;
  let fy = 0;
  let fz = 0;
  let mx = 0;
  let my = 0;
  let mz = 0;
  for (const [plate, sample] of samples) {
    const [cx, cy] = centre(plate) ?? [0, 0];
    fx += sample.fx;
    fy += sample.fy;
    fz += sample.fz;
    mx += sample.mx - cy * sample.fz;
    my += sample.my - cx * sample.fz;
    mz += sample.mz - cx * sample.fy - cy * sample.fx;
  }
  const [copX, copY] = plateCop(fx, fy, fz, mx, my, copMinFzN);
  return { fx, fy, fz, mx, my, mz, cop_x: copX, cop_y: copY };
}
