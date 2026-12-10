import { computePixelBoxes } from '../features/imaging/detectionGeometry';
import type { Detection } from '../types';

describe('computePixelBoxes (F24 box convention)', () => {
  const detections: Detection[] = [
    { label: 'fracture', confidence: 0.87, x: 0.41, y: 0.52, w: 0.12, h: 0.09 },
    { label: 'fracture', confidence: 0.55, x: 0.6, y: 0.3, w: 0.08, h: 0.07 },
  ];

  it('maps normalized top-left/size boxes to pixels at any display size', () => {
    const small = computePixelBoxes(detections, 400, 300);
    expect(small[0]).toEqual({
      label: 'fracture 87%',
      x: 0.41 * 400,
      y: 0.52 * 300,
      w: 0.12 * 400,
      h: 0.09 * 300,
    });
    const large = computePixelBoxes(detections, 1600, 1200);
    expect(large[1]).toEqual({
      label: 'fracture 55%',
      x: 0.6 * 1600,
      y: 0.3 * 1200,
      w: 0.08 * 1600,
      h: 0.07 * 1200,
    });
  });

  it('returns no boxes for an empty or zero-size stage', () => {
    expect(computePixelBoxes([], 400, 300)).toEqual([]);
    expect(computePixelBoxes(detections, 0, 300)).toEqual([]);
  });
});
