import fs from 'fs';
import path from 'path';
import {
  angleDeg,
  decodeVolume,
  distanceMm,
  ellipseAreaMm2,
  extractSlice,
  gaussianKernel,
  gaussianSmooth,
  medianFilter,
  polygonAreaMm2,
  rectangleAreaMm2,
  roiStats,
  unsharpMask,
  windowLevel,
  type VolumeMeta,
} from '../features/imaging/lab/imageMath';

// Reference outputs handed over in docs/f20-references (exact match expected).
const vectors = JSON.parse(
  fs.readFileSync(
    path.resolve(__dirname, '../../../docs/f20-references/test_vectors.json'),
    'utf-8',
  ),
) as Record<string, number[][]>;

const flat = (m: number[][]) => m.flat();
const input = flat(vectors.input);

describe('F20 enhancement filters match the reference vectors', () => {
  it('Gaussian kernel σ=1', () => {
    const kernel = Array.from(gaussianKernel(1));
    (vectors.gaussian_kernel_sigma1 as unknown as number[]).forEach((w, i) =>
      expect(kernel[i]).toBeCloseTo(w, 6),
    );
  });
  it.each([
    ['gaussian_sigma1', () => gaussianSmooth(input, 8, 8, 1)],
    ['gaussian_sigma2', () => gaussianSmooth(input, 8, 8, 2)],
    ['unsharp_sigma2_amount1', () => unsharpMask(input, 8, 8, { sigma: 2, amount: 1 })],
    ['median_3x3', () => medianFilter(input, 8, 8, 3)],
    ['median_5x5', () => medianFilter(input, 8, 8, 5)],
    ['window_bone_c170_w140', () => windowLevel(input, 170, 140)],
    ['window_identity_c128_w256', () => windowLevel(input, 128, 256)],
  ])('%s', (key, run) => {
    expect(Array.from(run())).toEqual(flat(vectors[key]));
  });
});

describe('volume decoding and MPR', () => {
  const meta: VolumeMeta = {
    dimensions: { slices: 2, rows: 2, columns: 3 },
    spacing_mm: { slice: 2, row: 0.5, column: 0.5 },
    modality: 'CT',
    is_volume: false,
    encoding: { dtype: 'int16', scale: 1, offset: 0 },
    display: {
      window_center: 0,
      window_width: 100,
      value_min: 0,
      value_max: 11,
      units: 'HU',
      spacing_known: true,
    },
  };
  // value = z*100 + y*10 + x
  const raw = new Int16Array([0, 1, 2, 10, 11, 12, 100, 101, 102, 110, 111, 112]);
  const volume = decodeVolume(meta, raw.buffer);

  it('slices the three planes with the right spacing', () => {
    expect(Array.from(extractSlice(volume, 'axial', 1).values)).toEqual([
      100, 101, 102, 110, 111, 112,
    ]);
    const coronal = extractSlice(volume, 'coronal', 1);
    expect([coronal.width, coronal.height, coronal.spacingY]).toEqual([3, 2, 2]);
    expect(Array.from(coronal.values)).toEqual([110, 111, 112, 10, 11, 12]); // head at the top
    const sagittal = extractSlice(volume, 'sagittal', 2);
    expect(Array.from(sagittal.values)).toEqual([102, 112, 2, 12]);
  });

  it('applies scale and offset for uint16 data', () => {
    const scaled = decodeVolume(
      { ...meta, encoding: { dtype: 'uint16', scale: 0.5, offset: -10 } },
      new Uint16Array([0, 2, 4, 6, 8, 10, 12, 14, 16, 18, 20, 22]).buffer,
    );
    expect(scaled.values[2]).toBe(-8);
  });
});

describe('measurements in millimetres', () => {
  it('distance, angle and areas use the pixel spacing', () => {
    expect(distanceMm([0, 0], [3, 4], 1, 1)).toBe(5);
    expect(distanceMm([0, 0], [10, 0], 0.5, 1)).toBe(5);
    expect(angleDeg([1, 0], [0, 0], [0, 1])).toBeCloseTo(90);
    expect(
      polygonAreaMm2(
        [
          [0, 0],
          [4, 0],
          [4, 3],
        ],
        1,
        1,
      ),
    ).toBe(6);
    expect(rectangleAreaMm2([0, 0], [10, 10], 0.5, 0.5)).toBe(25);
    expect(ellipseAreaMm2([0, 0], [2, 2], 1, 1)).toBeCloseTo(Math.PI);
  });

  it('ROI statistics average the pixels inside the polygon', () => {
    const slice = {
      values: new Float32Array([1, 1, 1, 1, 5, 5, 1, 5, 5]),
      width: 3,
      height: 3,
      spacingX: 1,
      spacingY: 1,
    };
    const stats = roiStats(slice, [
      [1, 1],
      [3, 1],
      [3, 3],
      [1, 3],
    ]);
    expect(stats.n).toBe(4);
    expect(stats.mean).toBe(5);
  });
});
