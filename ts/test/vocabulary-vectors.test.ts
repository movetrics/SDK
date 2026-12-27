// vectors/vocabulary.json: the same frames give the same samples, events and gaps in every client (contract
// K4). Expected values come from the contract's formulas (tools/gen_vocabulary_vectors.py), not from Python.

import { describe, test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { fromHex } from './support.ts';
import { StreamDecoder, type StreamItem } from '../src/stream.ts';
import { SampleConverter, combine, type Sample } from '../src/vocabulary.ts';

interface VocabularyCase {
  readonly id: string;
  readonly rate_hz: number | null;
  readonly frames: readonly string[];
  readonly expected: readonly Record<string, unknown>[];
}

interface CombineCase {
  readonly id: string;
  readonly frames: readonly string[];
  readonly expected: Readonly<Record<string, number | null>>;
}

const VECTORS = fileURLToPath(new URL('../../vectors/vocabulary.json', import.meta.url));
const document = JSON.parse(readFileSync(VECTORS, 'utf8')) as {
  cases: VocabularyCase[];
  combine: { cases: CombineCase[] };
};
const cases = document.cases;

describe('vocabulary vectors (vocabulary.json)', () => {
  test('the file has its seven cases', () => assert.equal(cases.length, 7));
  for (const vector of cases) {
    test(vector.id, () => {
      const decoder = new StreamDecoder();
      const items: StreamItem[] = [];
      for (const frame of vector.frames) items.push(...decoder.pushItems(fromHex(frame)));
      const got = [...new SampleConverter(vector.rate_hz).convert(items)] as unknown as Record<string, unknown>[];
      assert.equal(got.length, vector.expected.length);
      got.forEach((actual, index) => {
        const expected = vector.expected[index]!;
        assert.deepEqual(Object.keys(actual).sort(), Object.keys(expected).sort(), `item ${index} fields`);
        for (const [key, want] of Object.entries(expected)) {
          const have = actual[key];
          if (want === null) assert.ok(Number.isNaN(have), `${index}.${key} should be NaN`);
          else if (typeof want === 'number' && !Number.isInteger(want)) {
            assert.ok(Math.abs((have as number) - want) <= 1e-9, `${index}.${key}: ${String(have)} vs ${want}`);
          } else assert.deepEqual(have, want, `${index}.${key}`);
        }
      });
    });
  }
});

// The expected numbers come from the feet, not from the formula of combine(): the sign of the lever of fy was wrong
// until 23 Dec 2026 and equalled Studio's own column, so comparing with Studio could not show it.
describe('two plates give what one large plate under both feet would (vocabulary.json, combine)', () => {
  test('the file has its six cases', () => assert.equal(document.combine.cases.length, 6));
  for (const vector of document.combine.cases) {
    test(vector.id, () => {
      const decoder = new StreamDecoder();
      const items = vector.frames.flatMap((frame) => [...decoder.pushItems(fromHex(frame))]);
      const samples = new Map<number, Sample>();
      for (const item of new SampleConverter(1000).convert(items)) {
        if (item.kind === 'sample') samples.set(item.plate, item);
      }
      const got = combine(samples) as unknown as Record<string, number>;
      assert.deepEqual(Object.keys(got).sort(), Object.keys(vector.expected).sort());
      for (const [key, want] of Object.entries(vector.expected)) {
        if (want === null) assert.ok(Number.isNaN(got[key]), `${key} should be NaN`);
        else assert.ok(Math.abs(got[key]! - want) <= 1e-9, `${key}: ${got[key]} vs ${want}`);
      }
    });
  }
});

test('plates that stand elsewhere are combined about the origin their centres are given from', () => {
  // Two feet of 400 N without a push to the side, 10 cm in front of the origin on the left plate and 10 cm behind it on
  // the right one: together their pressure point is at the origin.
  const plate = (n: number, y: number): Sample => ({ kind: 'sample', t: 0, plate: n, fx: 0, fy: 0, fz: 400, mx: -400 * y, my: 0, mz: 0,
    cop_x: 0, cop_y: y, stamp: 0, raw: [0, 0, 0, 0, 0, 0] }) as unknown as Sample;
  const samples = new Map([[3, plate(3, 0.04)], [4, plate(4, -0.04)]]);
  assert.throws(() => combine(samples), RangeError);
  const got = combine(samples, 50, new Map([[3, [-0.155, -0.14]], [4, [0.155, 0.14]]]));
  assert.ok(Math.abs(got.cop_x) < 1e-12 && Math.abs(got.cop_y) < 1e-12);
  // A foot that pushes 50 N to the right 14 cm in front of the origin turns the floor clockwise.
  const push = new Map([[3, { ...plate(3, 0), fx: 50 }]]);
  assert.ok(Math.abs(combine(push, 50, new Map([[3, [0, -0.14]]])).mz - 7) < 1e-12);
});
