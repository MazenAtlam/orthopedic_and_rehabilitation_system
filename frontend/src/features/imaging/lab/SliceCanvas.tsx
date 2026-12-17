import React, { useEffect, useMemo, useRef, useState } from 'react';
import { renderSlice, type FilterName, type Point, type SliceImage } from './imageMath';
import { NEEDED, measure, type Measurement, type Tool, type ViewState } from './measurements';

interface SliceCanvasProps {
  slice: SliceImage;
  center: number;
  width: number;
  filter: FilterName;
  view: ViewState;
  onViewChange: (view: ViewState) => void;
  tool: Tool;
  measurements: Measurement[];
  onMeasure?: (m: Omit<Measurement, 'key' | 'plane' | 'slice'>) => void;
  spacingKnown: boolean;
  /** Crosshair in image coordinates (MPR). */
  crosshair?: Point | null;
  onPick?: (p: Point) => void;
  heightClass?: string;
  label?: string;
  selectedKey?: string | null;
}

/**
 * One slice on a canvas: window/level + filter, zoom (wheel), pan (drag),
 * rotation and flip, and the drawing tools. All geometry is kept in image
 * pixel coordinates, so measurements stay correct at any zoom or rotation.
 */
export const SliceCanvas: React.FC<SliceCanvasProps> = ({
  slice,
  center,
  width,
  filter,
  view,
  onViewChange,
  tool,
  measurements,
  onMeasure,
  spacingKnown,
  crosshair,
  onPick,
  heightClass = 'h-[420px]',
  label,
  selectedKey,
}) => {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const wrapRef = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ w: 600, h: 420 });
  const [draft, setDraft] = useState<Point[]>([]);
  const [hover, setHover] = useState<Point | null>(null);
  const drag = useRef<{ x: number; y: number; panX: number; panY: number } | null>(null);

  const pixels = useMemo(
    () => renderSlice(slice, center, width, filter),
    [slice, center, width, filter],
  );

  // The image as an offscreen bitmap (physical aspect ratio applied when drawn).
  const bitmap = useMemo(() => {
    if (typeof document === 'undefined') return null;
    const c = document.createElement('canvas');
    c.width = slice.width;
    c.height = slice.height;
    const ctx = c.getContext('2d');
    if (!ctx) return null;
    const img = ctx.createImageData(slice.width, slice.height);
    for (let i = 0; i < pixels.length; i += 1) {
      img.data[i * 4] = pixels[i];
      img.data[i * 4 + 1] = pixels[i];
      img.data[i * 4 + 2] = pixels[i];
      img.data[i * 4 + 3] = 255;
    }
    ctx.putImageData(img, 0, 0);
    return c;
  }, [pixels, slice.width, slice.height]);

  useEffect(() => {
    const el = wrapRef.current;
    if (!el || typeof ResizeObserver === 'undefined') return;
    const ro = new ResizeObserver(([entry]) =>
      setSize({
        w: Math.max(100, entry.contentRect.width),
        h: Math.max(100, entry.contentRect.height),
      }),
    );
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  // Physical size of the image in "mm-pixels" so non-square pixels look right.
  const physW = slice.width * slice.spacingX;
  const physH = slice.height * slice.spacingY;
  const rotated = view.rotation === 90 || view.rotation === 270;
  const fit =
    Math.min(size.w / (rotated ? physH : physW), size.h / (rotated ? physW : physH)) * 0.95;
  const scale = fit * view.zoom;

  /** image pixel -> canvas point */
  const toCanvas = (p: Point): Point => {
    let x = (p[0] - slice.width / 2) * slice.spacingX * scale;
    const y0 = (p[1] - slice.height / 2) * slice.spacingY * scale;
    if (view.flip) x = -x;
    const r = (view.rotation * Math.PI) / 180;
    return [
      size.w / 2 + view.panX + x * Math.cos(r) - y0 * Math.sin(r),
      size.h / 2 + view.panY + x * Math.sin(r) + y0 * Math.cos(r),
    ];
  };
  /** canvas point -> image pixel */
  const toImage = (cx: number, cy: number): Point => {
    const dx = cx - size.w / 2 - view.panX;
    const dy = cy - size.h / 2 - view.panY;
    const r = (-view.rotation * Math.PI) / 180;
    let x = dx * Math.cos(r) - dy * Math.sin(r);
    const y = dx * Math.sin(r) + dy * Math.cos(r);
    if (view.flip) x = -x;
    return [
      x / (slice.spacingX * scale) + slice.width / 2,
      y / (slice.spacingY * scale) + slice.height / 2,
    ];
  };

  useEffect(() => {
    const canvas = canvasRef.current;
    const ctx = canvas?.getContext('2d');
    if (!canvas || !ctx) return;
    const dpr = window.devicePixelRatio || 1;
    canvas.width = size.w * dpr;
    canvas.height = size.h * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.fillStyle = '#000';
    ctx.fillRect(0, 0, size.w, size.h);
    if (bitmap) {
      ctx.save();
      ctx.translate(size.w / 2 + view.panX, size.h / 2 + view.panY);
      ctx.rotate((view.rotation * Math.PI) / 180);
      if (view.flip) ctx.scale(-1, 1);
      ctx.imageSmoothingEnabled = view.zoom < 3;
      ctx.drawImage(
        bitmap,
        (-physW * scale) / 2,
        (-physH * scale) / 2,
        physW * scale,
        physH * scale,
      );
      ctx.restore();
    }

    const drawShape = (
      m: { tool: Measurement['tool']; points: Point[]; label?: string },
      color: string,
    ) => {
      const pts = m.points.map(toCanvas);
      if (!pts.length) return;
      ctx.strokeStyle = color;
      ctx.fillStyle = color;
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      if (m.tool === 'rectangle' && pts.length === 2) {
        const corners = [
          m.points[0],
          [m.points[1][0], m.points[0][1]],
          m.points[1],
          [m.points[0][0], m.points[1][1]],
        ] as Point[];
        corners.map(toCanvas).forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
        ctx.closePath();
      } else if (m.tool === 'ellipse' && pts.length === 2) {
        const rx = Math.abs(m.points[1][0] - m.points[0][0]) / 2;
        const ry = Math.abs(m.points[1][1] - m.points[0][1]) / 2;
        for (let i = 0; i <= 48; i += 1) {
          const t = (i / 48) * Math.PI * 2;
          const p = toCanvas([
            (m.points[0][0] + m.points[1][0]) / 2 + rx * Math.cos(t),
            (m.points[0][1] + m.points[1][1]) / 2 + ry * Math.sin(t),
          ]);
          if (i) ctx.lineTo(p[0], p[1]);
          else ctx.moveTo(p[0], p[1]);
        }
      } else {
        pts.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
        if (m.tool === 'area' && pts.length > 2) ctx.closePath();
      }
      ctx.stroke();
      if (m.tool === 'arrow' && pts.length === 2) {
        const [a, b] = pts;
        const ang = Math.atan2(b[1] - a[1], b[0] - a[0]);
        ctx.beginPath();
        ctx.moveTo(b[0], b[1]);
        ctx.lineTo(b[0] - 10 * Math.cos(ang - 0.4), b[1] - 10 * Math.sin(ang - 0.4));
        ctx.lineTo(b[0] - 10 * Math.cos(ang + 0.4), b[1] - 10 * Math.sin(ang + 0.4));
        ctx.closePath();
        ctx.fill();
      }
      pts.forEach(([x, y]) => ctx.fillRect(x - 2, y - 2, 4, 4));
      if (m.label) {
        const [x, y] = pts[pts.length - 1];
        ctx.font = '11px ui-sans-serif, system-ui';
        ctx.lineWidth = 3;
        ctx.strokeStyle = 'rgba(0,0,0,0.8)';
        ctx.strokeText(m.label, x + 6, y - 6);
        ctx.fillText(m.label, x + 6, y - 6);
      }
    };

    measurements.forEach((m) => drawShape(m, m.key === selectedKey ? '#f472b6' : '#facc15'));
    if (draft.length) {
      const preview =
        hover && NEEDED[tool]
          ? [...draft, hover]
          : hover && tool === 'area'
            ? [...draft, hover]
            : draft;
      drawShape({ tool: tool as Measurement['tool'], points: preview }, '#22d3ee');
    }
    if (crosshair) {
      const [x, y] = toCanvas(crosshair);
      ctx.strokeStyle = 'rgba(34,211,238,0.7)';
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(x, 0);
      ctx.lineTo(x, size.h);
      ctx.moveTo(0, y);
      ctx.lineTo(size.w, y);
      ctx.stroke();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [bitmap, size, view, measurements, draft, hover, crosshair, selectedKey, tool]);

  const finish = (points: Point[]) => {
    if (!onMeasure || tool === 'pan') return;
    const result = measure(tool, points, slice, spacingKnown);
    onMeasure({ tool, points, ...result });
    setDraft([]);
  };

  const position = (e: React.MouseEvent) => {
    const rect = canvasRef.current!.getBoundingClientRect();
    return { cx: e.clientX - rect.left, cy: e.clientY - rect.top };
  };

  return (
    <div
      ref={wrapRef}
      className={`relative ${heightClass} bg-black rounded-lg overflow-hidden select-none`}
    >
      <canvas
        ref={canvasRef}
        data-testid="slice-canvas"
        className={`absolute inset-0 w-full h-full ${tool === 'pan' ? 'cursor-grab' : 'cursor-crosshair'}`}
        onWheel={(e) => {
          const factor = e.deltaY < 0 ? 1.15 : 1 / 1.15;
          onViewChange({ ...view, zoom: Math.max(0.25, Math.min(16, view.zoom * factor)) });
        }}
        onMouseDown={(e) => {
          const { cx, cy } = position(e);
          if (tool === 'pan' || e.button === 1) {
            drag.current = { x: cx, y: cy, panX: view.panX, panY: view.panY };
            if (onPick && tool === 'pan') onPick(toImage(cx, cy));
            return;
          }
          if (!onMeasure) return;
          const p = toImage(cx, cy);
          if (tool === 'freehand') {
            setDraft([p]);
            return;
          }
          const next = [...draft, p];
          if (NEEDED[tool] && next.length >= (NEEDED[tool] as number)) finish(next);
          else setDraft(next);
        }}
        onMouseMove={(e) => {
          const { cx, cy } = position(e);
          if (drag.current) {
            onViewChange({
              ...view,
              panX: drag.current.panX + cx - drag.current.x,
              panY: drag.current.panY + cy - drag.current.y,
            });
            return;
          }
          const p = toImage(cx, cy);
          setHover(p);
          if (tool === 'freehand' && draft.length && e.buttons === 1) setDraft((d) => [...d, p]);
        }}
        onMouseUp={() => {
          drag.current = null;
          if (tool === 'freehand' && draft.length > 1) finish(draft);
        }}
        onMouseLeave={() => {
          drag.current = null;
          setHover(null);
        }}
        onDoubleClick={() => {
          if (tool === 'area' && draft.length >= 3) finish(draft);
        }}
      />
      {label && (
        <span className="absolute top-2 left-2 text-[10px] font-mono uppercase tracking-wider text-cyan-300 bg-black/60 px-1.5 py-0.5 rounded">
          {label}
        </span>
      )}
      <span className="absolute bottom-2 right-2 text-[10px] font-mono text-slate-300 bg-black/60 px-1.5 py-0.5 rounded">
        W {Math.round(width)} / L {Math.round(center)} • {view.zoom.toFixed(1)}×
        {hover &&
        hover[0] >= 0 &&
        hover[1] >= 0 &&
        hover[0] < slice.width &&
        hover[1] < slice.height
          ? ` • ${slice.values[Math.floor(hover[1]) * slice.width + Math.floor(hover[0])].toFixed(0)}`
          : ''}
      </span>
      {tool === 'area' && draft.length > 0 && (
        <span className="absolute bottom-2 left-2 text-[10px] text-cyan-200 bg-black/60 px-1.5 py-0.5 rounded">
          Double-click to close the area
        </span>
      )}
    </div>
  );
};
