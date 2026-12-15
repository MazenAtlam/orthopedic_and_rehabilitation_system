/**
 * Image-lab maths: volume decoding, MPR reslicing, window/level, enhancement
 * filters and measurements. Pure functions, no DOM, so they are unit-tested.
 *
 * Filters follow docs/f20-references exactly (8-bit display values,
 * BORDER_REFLECT_101, compute in float, round once with floor(v + 0.5)).
 */

export type Plane = 'axial' | 'coronal' | 'sagittal';
export type FilterName = 'none' | 'sharpen' | 'smooth' | 'denoise';

export interface VolumeMeta {
  dimensions: { slices: number; rows: number; columns: number };
  spacing_mm: { slice: number; row: number; column: number };
  modality: string;
  is_volume: boolean;
  encoding: { dtype: 'int16' | 'uint16'; scale: number; offset: number };
  display: {
    window_center: number;
    window_width: number;
    value_min: number;
    value_max: number;
    units: string;
    spacing_known: boolean;
  };
  patient?: Record<string, string | null>;
  study?: Record<string, string | number | null>;
  series?: Array<Record<string, string | number | boolean | null>>;
  instances?: Array<{ sop_instance_uid: string | null; instance_number: number }>;
  equipment?: Record<string, string | null>;
  acquisition?: Record<string, string | number | null>;
}

export interface Volume {
  meta: VolumeMeta;
  values: Float32Array; // z, y, x order, real-world values (HU for CT)
}

export interface SliceImage {
  values: Float32Array;
  width: number;
  height: number;
  /** mm per pixel along x (columns) and y (rows) of this slice. */
  spacingX: number;
  spacingY: number;
}

export type Point = [number, number];

/** Decode the backend's raw grid: value = stored * scale + offset. */
export function decodeVolume(meta: VolumeMeta, buffer: ArrayBuffer): Volume {
  const { slices, rows, columns } = meta.dimensions;
  const count = slices * rows * columns;
  const stored =
    meta.encoding.dtype === 'int16'
      ? new Int16Array(buffer, 0, count)
      : new Uint16Array(buffer, 0, count);
  const values = new Float32Array(count);
  const { scale, offset } = meta.encoding;
  for (let i = 0; i < count; i += 1) values[i] = stored[i] * scale + offset;
  return { meta, values };
}

export function sliceCount(meta: VolumeMeta, plane: Plane): number {
  const { slices, rows, columns } = meta.dimensions;
  return plane === 'axial' ? slices : plane === 'coronal' ? rows : columns;
}

/**
 * Multiplanar reformation: axial = (y, x) at z; coronal = (z, x) at y;
 * sagittal = (z, y) at x. Coronal and sagittal show the head (last slice) at the top.
 */
export function extractSlice(volume: Volume, plane: Plane, index: number): SliceImage {
  const { slices, rows, columns } = volume.meta.dimensions;
  const sp = volume.meta.spacing_mm;
  const v = volume.values;
  const plane2 = rows * columns;
  if (plane === 'axial') {
    const z = clampIndex(index, slices);
    return {
      values: v.subarray(z * plane2, (z + 1) * plane2),
      width: columns,
      height: rows,
      spacingX: sp.column,
      spacingY: sp.row,
    };
  }
  if (plane === 'coronal') {
    const y = clampIndex(index, rows);
    const out = new Float32Array(slices * columns);
    for (let z = 0; z < slices; z += 1) {
      const row = slices - 1 - z;
      for (let x = 0; x < columns; x += 1) out[row * columns + x] = v[z * plane2 + y * columns + x];
    }
    return { values: out, width: columns, height: slices, spacingX: sp.column, spacingY: sp.slice };
  }
  const x = clampIndex(index, columns);
  const out = new Float32Array(slices * rows);
  for (let z = 0; z < slices; z += 1) {
    const row = slices - 1 - z;
    for (let y = 0; y < rows; y += 1) out[row * rows + y] = v[z * plane2 + y * columns + x];
  }
  return { values: out, width: rows, height: slices, spacingX: sp.row, spacingY: sp.slice };
}

const clampIndex = (i: number, n: number) => Math.max(0, Math.min(n - 1, Math.round(i)));

/** DICOM PS3.3 C.11.2.1.2 LINEAR window/level to 0..255. */
export function windowLevel(
  values: ArrayLike<number>,
  center: number,
  width: number,
): Uint8ClampedArray {
  const out = new Uint8ClampedArray(values.length);
  const w = Math.max(1, width);
  const low = center - 0.5 - (w - 1) / 2;
  const high = center - 0.5 + (w - 1) / 2;
  for (let i = 0; i < values.length; i += 1) {
    const x = values[i];
    if (x <= low) out[i] = 0;
    else if (x > high) out[i] = 255;
    else out[i] = Math.floor(((x - (center - 0.5)) / (w - 1) + 0.5) * 255 + 0.5);
  }
  return out;
}

/** Reflect-101 index: … c b | a b c d | c b … */
function reflect(i: number, n: number): number {
  if (n === 1) return 0;
  let k = i;
  while (k < 0 || k >= n) k = k < 0 ? -k : 2 * (n - 1) - k;
  return k;
}

export function gaussianKernel(sigma: number): Float64Array {
  const radius = Math.ceil(3 * sigma);
  const kernel = new Float64Array(2 * radius + 1);
  let sum = 0;
  for (let k = -radius; k <= radius; k += 1) {
    const w = Math.exp(-(k * k) / (2 * sigma * sigma));
    kernel[k + radius] = w;
    sum += w;
  }
  for (let i = 0; i < kernel.length; i += 1) kernel[i] /= sum;
  return kernel;
}

/** Separable Gaussian, rows then columns, float result (no rounding). */
function gaussianFloat(
  src: ArrayLike<number>,
  width: number,
  height: number,
  sigma: number,
): Float64Array {
  const kernel = gaussianKernel(sigma);
  const radius = (kernel.length - 1) / 2;
  const tmp = new Float64Array(width * height);
  const out = new Float64Array(width * height);
  for (let y = 0; y < height; y += 1) {
    for (let x = 0; x < width; x += 1) {
      let acc = 0;
      for (let k = -radius; k <= radius; k += 1)
        acc += kernel[k + radius] * src[y * width + reflect(x + k, width)];
      tmp[y * width + x] = acc;
    }
  }
  for (let y = 0; y < height; y += 1) {
    for (let x = 0; x < width; x += 1) {
      let acc = 0;
      for (let k = -radius; k <= radius; k += 1)
        acc += kernel[k + radius] * tmp[reflect(y + k, height) * width + x];
      out[y * width + x] = acc;
    }
  }
  return out;
}

const toByte = (v: number) => Math.max(0, Math.min(255, Math.floor(v + 0.5)));

export function gaussianSmooth(
  src: ArrayLike<number>,
  width: number,
  height: number,
  sigma = 1,
): Uint8ClampedArray {
  const blurred = gaussianFloat(src, width, height, sigma);
  const out = new Uint8ClampedArray(width * height);
  for (let i = 0; i < out.length; i += 1) out[i] = toByte(blurred[i]);
  return out;
}

export function unsharpMask(
  src: ArrayLike<number>,
  width: number,
  height: number,
  { sigma = 2, amount = 1, threshold = 0 } = {},
): Uint8ClampedArray {
  const blurred = gaussianFloat(src, width, height, sigma);
  const out = new Uint8ClampedArray(width * height);
  for (let i = 0; i < out.length; i += 1) {
    const diff = src[i] - blurred[i];
    out[i] = toByte(Math.abs(diff) >= threshold ? src[i] + amount * diff : src[i]);
  }
  return out;
}

export function medianFilter(
  src: ArrayLike<number>,
  width: number,
  height: number,
  size = 3,
): Uint8ClampedArray {
  const radius = (size - 1) / 2;
  const out = new Uint8ClampedArray(width * height);
  const window: number[] = new Array(size * size);
  const mid = (size * size - 1) / 2;
  for (let y = 0; y < height; y += 1) {
    for (let x = 0; x < width; x += 1) {
      let n = 0;
      for (let dy = -radius; dy <= radius; dy += 1) {
        const yy = reflect(y + dy, height);
        for (let dx = -radius; dx <= radius; dx += 1)
          window[n++] = src[yy * width + reflect(x + dx, width)];
      }
      window.sort((a, b) => a - b);
      out[y * width + x] = window[mid];
    }
  }
  return out;
}

/** Display pipeline: window/level first, then the chosen F20 filter on 8-bit values. */
export function renderSlice(
  slice: SliceImage,
  center: number,
  width: number,
  filter: FilterName,
): Uint8ClampedArray {
  const display = windowLevel(slice.values, center, width);
  switch (filter) {
    case 'sharpen':
      return unsharpMask(display, slice.width, slice.height, { sigma: 2, amount: 1 });
    case 'smooth':
      return gaussianSmooth(display, slice.width, slice.height, 1);
    case 'denoise':
      return medianFilter(display, slice.width, slice.height, 3);
    default:
      return display;
  }
}

export interface WindowPreset {
  label: string;
  center: number;
  width: number;
}

/** CT presets are in HU; radiograph presets are the F20 8-bit display presets. */
export function windowPresets(meta: VolumeMeta): WindowPreset[] {
  const fromFile = {
    label: 'Default (from file)',
    center: meta.display.window_center,
    width: meta.display.window_width,
  };
  if (meta.modality === 'CT') {
    return [
      fromFile,
      { label: 'Bone', center: 300, width: 1500 },
      { label: 'Soft tissue', center: 40, width: 400 },
      { label: 'Lung', center: -600, width: 1500 },
      { label: 'Brain', center: 40, width: 80 },
    ];
  }
  // Map the F20 8-bit presets onto this image's value range.
  const lo = meta.display.value_min;
  const span = Math.max(1, meta.display.value_max - meta.display.value_min);
  const scaled = (label: string, c: number, w: number) => ({
    label,
    center: lo + (c / 255) * span,
    width: (w / 256) * span,
  });
  return [
    fromFile,
    scaled('Original', 128, 256),
    scaled('Bone', 170, 140),
    scaled('Soft tissue', 80, 120),
    scaled('High contrast', 128, 128),
  ];
}

// ---------- measurements (all in mm using the slice's pixel spacing) ----------

export function distanceMm(a: Point, b: Point, sx: number, sy: number): number {
  return Math.hypot((b[0] - a[0]) * sx, (b[1] - a[1]) * sy);
}

/** Angle ABC in degrees (vertex at b), measured in physical space. */
export function angleDeg(a: Point, b: Point, c: Point, sx = 1, sy = 1): number {
  const v1: Point = [(a[0] - b[0]) * sx, (a[1] - b[1]) * sy];
  const v2: Point = [(c[0] - b[0]) * sx, (c[1] - b[1]) * sy];
  const dot = v1[0] * v2[0] + v1[1] * v2[1];
  const norm = Math.hypot(...v1) * Math.hypot(...v2);
  if (!norm) return 0;
  return (Math.acos(Math.max(-1, Math.min(1, dot / norm))) * 180) / Math.PI;
}

/** Shoelace formula. */
export function polygonAreaMm2(points: Point[], sx: number, sy: number): number {
  let acc = 0;
  for (let i = 0; i < points.length; i += 1) {
    const [x1, y1] = points[i];
    const [x2, y2] = points[(i + 1) % points.length];
    acc += x1 * y2 - x2 * y1;
  }
  return (Math.abs(acc) / 2) * sx * sy;
}

export function rectangleAreaMm2(a: Point, b: Point, sx: number, sy: number): number {
  return Math.abs(b[0] - a[0]) * sx * Math.abs(b[1] - a[1]) * sy;
}

/** Ellipse inscribed in the box a-b. */
export function ellipseAreaMm2(a: Point, b: Point, sx: number, sy: number): number {
  return Math.PI * ((Math.abs(b[0] - a[0]) * sx) / 2) * ((Math.abs(b[1] - a[1]) * sy) / 2);
}

export function pathLengthMm(points: Point[], sx: number, sy: number): number {
  let total = 0;
  for (let i = 1; i < points.length; i += 1) total += distanceMm(points[i - 1], points[i], sx, sy);
  return total;
}

/** Mean and standard deviation of the values inside a polygon (ROI statistics). */
export function roiStats(
  slice: SliceImage,
  points: Point[],
): { mean: number; sd: number; n: number } {
  if (points.length < 3) return { mean: 0, sd: 0, n: 0 };
  const xs = points.map((p) => p[0]);
  const ys = points.map((p) => p[1]);
  let sum = 0;
  let sq = 0;
  let n = 0;
  for (
    let y = Math.max(0, Math.floor(Math.min(...ys)));
    y <= Math.min(slice.height - 1, Math.ceil(Math.max(...ys)));
    y += 1
  ) {
    for (
      let x = Math.max(0, Math.floor(Math.min(...xs)));
      x <= Math.min(slice.width - 1, Math.ceil(Math.max(...xs)));
      x += 1
    ) {
      if (insidePolygon([x + 0.5, y + 0.5], points)) {
        const v = slice.values[y * slice.width + x];
        sum += v;
        sq += v * v;
        n += 1;
      }
    }
  }
  if (!n) return { mean: 0, sd: 0, n: 0 };
  const mean = sum / n;
  return { mean, sd: Math.sqrt(Math.max(0, sq / n - mean * mean)), n };
}

export function insidePolygon(p: Point, poly: Point[]): boolean {
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i, i += 1) {
    const [xi, yi] = poly[i];
    const [xj, yj] = poly[j];
    if (yi > p[1] !== yj > p[1] && p[0] < ((xj - xi) * (p[1] - yi)) / (yj - yi) + xi)
      inside = !inside;
  }
  return inside;
}
