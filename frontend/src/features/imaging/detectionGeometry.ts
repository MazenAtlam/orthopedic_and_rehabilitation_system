import type { Detection } from '../../types';

export interface PixelBox {
  label: string;
  x: number;
  y: number;
  w: number;
  h: number;
}

export function computePixelBoxes(
  detections: Detection[],
  width: number,
  height: number,
): PixelBox[] {
  if (width <= 0 || height <= 0) {
    return [];
  }
  return detections.map((box) => ({
    // C8 / D19: the box shows the finding only, never a confidence value.
    label: box.label,
    x: box.x * width,
    y: box.y * height,
    w: box.w * width,
    h: box.h * height,
  }));
}

export function drawDetectionBoxes(
  canvas: HTMLCanvasElement,
  detections: Detection[],
  width: number,
  height: number,
  showBoxes: boolean,
): PixelBox[] {
  canvas.width = Math.max(0, Math.round(width));
  canvas.height = Math.max(0, Math.round(height));
  let ctx: CanvasRenderingContext2D | null = null;
  try {
    ctx = canvas.getContext('2d');
  } catch {
    ctx = null;
  }
  if (!ctx) {
    return showBoxes ? computePixelBoxes(detections, width, height) : [];
  }
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  if (!showBoxes || detections.length === 0 || width <= 0 || height <= 0) {
    return [];
  }

  const boxes = computePixelBoxes(detections, width, height);
  ctx.lineWidth = 2;
  ctx.font = '12px monospace';

  for (const box of boxes) {
    ctx.strokeStyle = '#f43f5e';
    ctx.fillStyle = 'rgba(244, 63, 94, 0.14)';
    ctx.fillRect(box.x, box.y, box.w, box.h);
    ctx.strokeRect(box.x, box.y, box.w, box.h);

    const textWidth = Math.max(68, box.label.length * 7.2 + 8);
    const badgeHeight = 18;
    const badgeY = box.y >= badgeHeight ? box.y - badgeHeight : box.y;
    ctx.fillStyle = '#e11d48';
    ctx.fillRect(box.x, badgeY, textWidth, badgeHeight);
    ctx.fillStyle = '#ffffff';
    ctx.fillText(box.label, box.x + 4, badgeY + 13);
  }
  return boxes;
}
