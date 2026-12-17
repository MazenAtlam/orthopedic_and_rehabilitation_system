import {
  angleDeg,
  distanceMm,
  ellipseAreaMm2,
  pathLengthMm,
  polygonAreaMm2,
  rectangleAreaMm2,
  roiStats,
  type Plane,
  type Point,
  type SliceImage,
} from './imageMath';

/** Drawing tools, measurement records and the canvas view state of the image lab. */

export type Tool =
  'pan' | 'distance' | 'angle' | 'area' | 'rectangle' | 'ellipse' | 'arrow' | 'freehand';

export interface Measurement {
  key: string;
  tool: Exclude<Tool, 'pan'>;
  points: Point[];
  plane: Plane;
  slice: number;
  value: number | null;
  unit: string;
  label: string;
  annotationId?: number;
  note?: string | null;
}

export interface ViewState {
  zoom: number;
  panX: number;
  panY: number;
  rotation: 0 | 90 | 180 | 270;
  flip: boolean;
}

export const INITIAL_VIEW: ViewState = { zoom: 1, panX: 0, panY: 0, rotation: 0, flip: false };

/** Points each tool needs before it is finished (area/freehand end on double-click / mouse-up). */
export const NEEDED: Partial<Record<Tool, number>> = {
  distance: 2,
  arrow: 2,
  rectangle: 2,
  ellipse: 2,
  angle: 3,
};

export function measure(
  tool: Measurement['tool'],
  points: Point[],
  slice: SliceImage,
  spacingKnown: boolean,
): Pick<Measurement, 'value' | 'unit' | 'label'> {
  const sx = slice.spacingX;
  const sy = slice.spacingY;
  const len = spacingKnown ? 'mm' : 'px';
  const area = spacingKnown ? 'mm²' : 'px²';
  const fmt = (v: number) => (v >= 100 ? v.toFixed(0) : v.toFixed(1));
  switch (tool) {
    case 'distance': {
      const v = distanceMm(points[0], points[1], sx, sy);
      return { value: v, unit: len, label: `${fmt(v)} ${len}` };
    }
    case 'angle': {
      const v = angleDeg(points[0], points[1], points[2], sx, sy);
      return { value: v, unit: '°', label: `${v.toFixed(1)}°` };
    }
    case 'area':
    case 'freehand': {
      if (tool === 'freehand' && points.length < 3) {
        const v = pathLengthMm(points, sx, sy);
        return { value: v, unit: len, label: `${fmt(v)} ${len}` };
      }
      const v = polygonAreaMm2(points, sx, sy);
      const stats = roiStats(slice, points);
      return {
        value: v,
        unit: area,
        label: `${fmt(v)} ${area} • mean ${stats.mean.toFixed(0)} ± ${stats.sd.toFixed(0)}`,
      };
    }
    case 'rectangle': {
      const v = rectangleAreaMm2(points[0], points[1], sx, sy);
      return { value: v, unit: area, label: `${fmt(v)} ${area}` };
    }
    case 'ellipse': {
      const v = ellipseAreaMm2(points[0], points[1], sx, sy);
      return { value: v, unit: area, label: `${fmt(v)} ${area}` };
    }
    default:
      return { value: null, unit: '', label: 'Arrow' };
  }
}
