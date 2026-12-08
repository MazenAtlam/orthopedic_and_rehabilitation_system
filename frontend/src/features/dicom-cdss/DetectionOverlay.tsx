import React, { useCallback, useEffect, useRef, useState } from 'react';
import { imagingApi } from '../../api/endpoints';
import type { Detection } from '../../types';
import { drawDetectionBoxes } from './detectionGeometry';

export interface DetectionOverlayProps {
  resultId?: number | null;
  detections: Detection[];
  showBoxes: boolean;
  onToggleBoxes?: () => void;
  fallbackWidth?: number;
  fallbackHeight?: number;
}

interface LoadedPreview {
  forResultId: number;
  src: string | null;
  bakedOverlay: boolean;
}

export const DetectionOverlay: React.FC<DetectionOverlayProps> = ({
  resultId,
  detections,
  showBoxes,
  onToggleBoxes,
  fallbackWidth = 320,
  fallbackHeight = 240,
}) => {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const imgRef = useRef<HTMLImageElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  const [loaded, setLoaded] = useState<LoadedPreview | null>(null);

  const activePreview = resultId && loaded?.forResultId === resultId ? loaded : null;
  const imageSrc = activePreview?.src ?? null;
  const usingBakedOverlay = activePreview?.bakedOverlay ?? false;

  useEffect(() => {
    if (!resultId) {
      return undefined;
    }

    let active = true;
    let objectUrl: string | null = null;

    const revoke = () => {
      if (objectUrl && typeof URL.revokeObjectURL === 'function') {
        URL.revokeObjectURL(objectUrl);
      }
      objectUrl = null;
    };

    (async () => {
      try {
        const cleanResp = await imagingApi.fetchCdssImageBlob(resultId, 0);
        if (!active) return;
        const src =
          typeof URL.createObjectURL === 'function' ? URL.createObjectURL(cleanResp.data) : null;
        objectUrl = src;
        setLoaded({ forResultId: resultId, src, bakedOverlay: false });
      } catch {
        try {
          const fallbackResp = await imagingApi.fetchCdssImageBlob(resultId, 1);
          if (!active) return;
          const src =
            typeof URL.createObjectURL === 'function'
              ? URL.createObjectURL(fallbackResp.data)
              : null;
          objectUrl = src;
          setLoaded({ forResultId: resultId, src, bakedOverlay: true });
        } catch {
          if (!active) return;
          setLoaded({ forResultId: resultId, src: null, bakedOverlay: false });
        }
      }
    })();

    return () => {
      active = false;
      revoke();
    };
  }, [resultId]);

  const redraw = useCallback(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const target = imgRef.current ?? containerRef.current;
    const rect = target?.getBoundingClientRect();
    const width = rect && rect.width > 0 ? rect.width : fallbackWidth;
    const height = rect && rect.height > 0 ? rect.height : fallbackHeight;
    drawDetectionBoxes(
      canvas,
      detections,
      width,
      height,
      showBoxes && !usingBakedOverlay,
    );
  }, [detections, fallbackHeight, fallbackWidth, showBoxes, usingBakedOverlay]);

  useEffect(() => {
    redraw();
  }, [redraw, imageSrc]);

  useEffect(() => {
    const node = containerRef.current;
    if (!node || typeof ResizeObserver === 'undefined') return undefined;
    const observer = new ResizeObserver(() => {
      redraw();
    });
    observer.observe(node);
    return () => observer.disconnect();
  }, [redraw]);

  return (
    <div className="space-y-2" data-testid="cdss-detection-overlay">
      {onToggleBoxes && (
        <div className="flex items-center justify-between text-xs text-slate-600">
          <span>Fracture boxes ({detections.length})</span>
          <button
            type="button"
            onClick={onToggleBoxes}
            className="text-indigo-600 hover:text-indigo-800 font-medium"
          >
            {showBoxes ? 'Hide boxes' : 'Show boxes'}
          </button>
        </div>
      )}
      <div
        ref={containerRef}
        data-testid="cdss-overlay-stage"
        className="relative w-full rounded-lg overflow-hidden bg-slate-950 border border-slate-800 flex items-center justify-center min-h-[180px]"
      >
        {imageSrc ? (
          <img
            ref={imgRef}
            src={imageSrc}
            alt="Radiograph preview"
            onLoad={redraw}
            className="block w-full h-auto select-none"
          />
        ) : (
          <div className="py-10 px-4 text-center text-[11px] font-mono text-slate-400">
            Orthanc preview unavailable — normalized canvas ready
          </div>
        )}
        <canvas
          ref={canvasRef}
          data-testid="cdss-overlay-canvas"
          className="absolute inset-0 w-full h-full pointer-events-none"
        />
      </div>
    </div>
  );
};
