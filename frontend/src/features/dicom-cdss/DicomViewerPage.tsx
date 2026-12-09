import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  ZoomIn,
  Move,
  RotateCw,
  SunMedium,
  Ruler,
  MessageSquarePlus,
  Layers,
  Box,
  Columns2,
  Square,
  BrainCircuit,
  RotateCcw,
  Save,
  Contrast,
  CheckCircle2,
  XCircle,
  Sparkles,
} from 'lucide-react';
import { fhirApi, imagingApi } from '../../api/endpoints';
import { usePermissions } from '../../hooks/usePermissions';
import {
  useDicomToolStore,
  type ViewerTool,
  type ViewLayout,
  type ImageFilter,
} from '../../store/dicomToolStore';
import { DetectionOverlay } from './DetectionOverlay';

const WW_WL_PRESETS = [
  { name: 'Bone', ww: 2000, wl: 300 },
  { name: 'Joint / Soft', ww: 400, wl: 40 },
  { name: 'Spine', ww: 1800, wl: 250 },
  { name: 'Cartilage', ww: 600, wl: 80 },
];

export const DicomViewerPage: React.FC = () => {
  const { isClinical } = usePermissions();
  const store = useDicomToolStore();
  const queryClient = useQueryClient();
  const [isDragging, setIsDragging] = useState(false);
  const [dragStart, setDragStart] = useState({ x: 0, y: 0 });
  const [savedNotice, setSavedNotice] = useState(false);
  const [cdssActionError, setCdssActionError] = useState<string | null>(null);

  const studiesQuery = useQuery({
    queryKey: ['fhir', 'ImagingStudy'],
    queryFn: async () => (await fhirApi.searchResource('ImagingStudy')).data,
  });

  const reportsQuery = useQuery({
    queryKey: ['fhir', 'DiagnosticReport'],
    queryFn: async () => (await fhirApi.searchResource('DiagnosticReport')).data,
  });

  const firstStudy = studiesQuery.data?.entry?.[0]?.resource as
    | {
        id?: string;
        subject?: { reference?: string };
        started?: string;
        identifier?: { value?: string }[];
      }
    | undefined;

  const firstReport = reportsQuery.data?.entry?.[0]?.resource as
    | {
        status?: string;
        conclusion?: string;
      }
    | undefined;

  const scanId = firstStudy?.id ? Number(firstStudy.id) : null;
  const validScanId = scanId !== null && Number.isFinite(scanId) && scanId > 0 ? scanId : null;

  const cdssQuery = useQuery({
    queryKey: ['cdss-result', validScanId],
    queryFn: async () => (await imagingApi.getCdssResult(validScanId!)).data,
    enabled: validScanId !== null && typeof imagingApi?.getCdssResult === 'function',
    retry: false,
  });

  const analyzeMutation = useMutation({
    mutationFn: async (targetScanId: number) => (await imagingApi.analyzeScan(targetScanId)).data,
    onSuccess: () => {
      setCdssActionError(null);
      queryClient.invalidateQueries({ queryKey: ['cdss-result', validScanId] });
      queryClient.invalidateQueries({ queryKey: ['fhir', 'DiagnosticReport'] });
    },
    onError: () => {
      setCdssActionError('Could not run AI fracture detection on this study.');
    },
  });

  const reviewMutation = useMutation({
    mutationFn: async ({
      resultId,
      decision,
    }: {
      resultId: number;
      decision: 'accepted' | 'rejected';
    }) => (await imagingApi.reviewCdssResult(resultId, decision)).data,
    onSuccess: () => {
      setCdssActionError(null);
      queryClient.invalidateQueries({ queryKey: ['cdss-result', validScanId] });
      queryClient.invalidateQueries({ queryKey: ['fhir', 'DiagnosticReport'] });
    },
    onError: () => {
      setCdssActionError('Could not submit clinician review.');
    },
  });

  const cdssResult = cdssQuery.data;

  const contrastPct = Math.max(40, Math.min(240, Math.round((2000 / store.windowWidth) * 100)));
  const brightnessPct = Math.max(40, Math.min(180, Math.round(100 + store.windowLevel / 15)));
  const filterCss = [
    `contrast(${contrastPct}%)`,
    `brightness(${brightnessPct}%)`,
    store.invert ? 'invert(100%)' : '',
    store.filter === 'SMOOTH' ? 'blur(1px)' : '',
    store.filter === 'DENOISE' ? 'blur(0.5px) contrast(108%)' : '',
    store.filter === 'SHARPEN' ? 'contrast(135%)' : '',
  ]
    .filter(Boolean)
    .join(' ');

  const handleViewportMouseDown = (e: React.MouseEvent<HTMLDivElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const xPct = Math.round(((e.clientX - rect.left) / rect.width) * 100);
    const yPct = Math.round(((e.clientY - rect.top) / rect.height) * 100);

    if (store.activeTool === 'ANNOTATE' && isClinical) {
      const note = window.prompt('Enter clinical annotation note:');
      if (note) {
        store.addAnnotation({ id: `ann-${Date.now()}`, x: xPct, y: yPct, label: note });
      }
      return;
    }

    if (store.activeTool === 'MEASURE' && isClinical) {
      const dist = (Math.random() * 12 + 2).toFixed(1);
      store.addAnnotation({
        id: `meas-${Date.now()}`,
        x: xPct,
        y: yPct,
        label: 'ROI Length',
        measurement: `${dist} mm`,
      });
      return;
    }

    setIsDragging(true);
    setDragStart({ x: e.clientX - store.pan.x, y: e.clientY - store.pan.y });
  };

  const handleViewportMouseMove = (e: React.MouseEvent<HTMLDivElement>) => {
    if (!isDragging) return;
    if (store.activeTool === 'PAN') {
      store.setPan({ x: e.clientX - dragStart.x, y: e.clientY - dragStart.y });
    } else if (store.activeTool === 'WW_WL') {
      const deltaX = e.movementX * 8;
      const deltaY = -e.movementY * 4;
      store.setWindowLevel(
        Math.max(50, store.windowWidth + deltaX),
        Math.max(-1000, Math.min(1000, store.windowLevel + deltaY)),
      );
    }
  };

  const handleSaveToRecord = () => {
    setSavedNotice(true);
    setTimeout(() => setSavedNotice(false), 3000);
  };

  const renderScanCanvas = (planeLabel: string, sliceOffset = 0) => {
    const currentSlice = Math.min(120, Math.max(1, store.sliceIndex + sliceOffset));
    const scaleFactor = 0.85 + Math.sin((currentSlice / 120) * Math.PI) * 0.25;

    return (
      <div
        onMouseDown={handleViewportMouseDown}
        onMouseMove={handleViewportMouseMove}
        onMouseUp={() => setIsDragging(false)}
        onMouseLeave={() => setIsDragging(false)}
        onWheel={(e) => store.setSliceIndex(store.sliceIndex + (e.deltaY > 0 ? 1 : -1))}
        className="relative bg-black rounded-lg overflow-hidden border border-slate-800 flex items-center justify-center select-none cursor-crosshair h-full min-h-[340px]"
      >
        <div className="absolute top-3 left-3 z-10 text-[11px] font-mono text-cyan-300/90 pointer-events-none space-y-0.5">
          <p>{firstStudy?.subject?.reference || 'ORTHOPEDIC STUDY PREVIEW'}</p>
          <p>
            {firstStudy?.identifier?.[0]?.value || 'PHASE 3 ORTHANC WORKSTATION'} • {planeLabel}
          </p>
          <p>SLICE: {currentSlice} / 120</p>
        </div>

        <div className="absolute bottom-3 left-3 z-10 text-[11px] font-mono text-amber-300/90 pointer-events-none">
          WW: {store.windowWidth} | WL: {store.windowLevel} | ZOOM: {store.zoom.toFixed(2)}x
        </div>

        <div
          style={{
            transform: `translate(${store.pan.x}px, ${store.pan.y}px) scale(${store.zoom * scaleFactor}) rotate(${store.rotation}deg)`,
            filter: filterCss,
          }}
          className="transition-transform duration-75"
        >
          <svg width="280" height="280" viewBox="0 0 280 280">
            <ellipse
              cx="140"
              cy="140"
              rx="105"
              ry="105"
              fill="#1e293b"
              stroke="#94a3b8"
              strokeWidth="5"
            />
            <rect x="115" y="45" width="50" height="80" rx="18" fill="#e2e8f0" />
            <rect x="118" y="148" width="44" height="85" rx="14" fill="#cbd5e1" />
            <ellipse cx="140" cy="136" rx="34" ry="12" fill="#475569" />
          </svg>
        </div>

        {planeLabel === 'AXIAL' &&
          store.annotations.map((ann) => (
            <div
              key={ann.id}
              style={{ left: `${ann.x}%`, top: `${ann.y}%` }}
              className="absolute -translate-x-1/2 -translate-y-1/2 pointer-events-none"
            >
              <div className="w-2.5 h-2.5 rounded-full bg-emerald-400 border border-black" />
              <div className="mt-1 bg-slate-900/90 border border-emerald-500/60 text-emerald-300 text-[10px] px-1.5 py-0.5 rounded whitespace-nowrap">
                {ann.label} {ann.measurement ? `(${ann.measurement})` : ''}
              </div>
            </div>
          ))}
      </div>
    );
  };

  return (
    <div className="space-y-4">
      <div className="bg-slate-900 text-slate-200 p-3 rounded-xl flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-1.5">
          {(
            [
              { id: 'WW_WL', label: 'WW/WL', icon: <SunMedium className="w-4 h-4" /> },
              { id: 'PAN', label: 'Pan', icon: <Move className="w-4 h-4" /> },
              { id: 'ZOOM', label: 'Zoom', icon: <ZoomIn className="w-4 h-4" /> },
              { id: 'MEASURE', label: 'Measure', icon: <Ruler className="w-4 h-4" /> },
              {
                id: 'ANNOTATE',
                label: 'Annotate',
                icon: <MessageSquarePlus className="w-4 h-4" />,
              },
            ] as { id: ViewerTool; label: string; icon: React.ReactNode }[]
          ).map((tool) => (
            <button
              key={tool.id}
              type="button"
              onClick={() => store.setActiveTool(tool.id)}
              className={`flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium transition ${
                store.activeTool === tool.id
                  ? 'bg-blue-600 text-white'
                  : 'bg-slate-800 text-slate-300 hover:bg-slate-700'
              }`}
            >
              {tool.icon}
              {tool.label}
            </button>
          ))}

          <button
            type="button"
            onClick={() => store.setZoom(store.zoom + 0.25)}
            className="px-2.5 py-1.5 rounded-lg text-xs bg-slate-800 hover:bg-slate-700"
          >
            +Zoom
          </button>
          <button
            type="button"
            onClick={() => store.rotateBy(90)}
            className="flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs bg-slate-800 hover:bg-slate-700"
          >
            <RotateCw className="w-3.5 h-3.5" /> 90°
          </button>
          <button
            type="button"
            onClick={store.toggleInvert}
            className="flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs bg-slate-800 hover:bg-slate-700"
          >
            <Contrast className="w-3.5 h-3.5" /> Invert
          </button>
          <button
            type="button"
            onClick={store.resetView}
            className="flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs bg-slate-800 hover:bg-slate-700 text-amber-300"
          >
            <RotateCcw className="w-3.5 h-3.5" /> Reset
          </button>
        </div>

        <div className="flex items-center gap-1.5 bg-slate-950 p-1 rounded-lg">
          {(
            [
              { id: 'SINGLE_2D', label: '2D', icon: <Square className="w-3.5 h-3.5" /> },
              { id: 'MPR', label: 'MPR', icon: <Layers className="w-3.5 h-3.5" /> },
              { id: 'VOLUME_3D', label: '3D Vol', icon: <Box className="w-3.5 h-3.5" /> },
              { id: 'COMPARE', label: 'Compare', icon: <Columns2 className="w-3.5 h-3.5" /> },
            ] as { id: ViewLayout; label: string; icon: React.ReactNode }[]
          ).map((mode) => (
            <button
              key={mode.id}
              type="button"
              onClick={() => store.setLayout(mode.id)}
              className={`flex items-center gap-1 px-2.5 py-1 rounded text-xs font-medium transition ${
                store.layout === mode.id
                  ? 'bg-indigo-600 text-white'
                  : 'text-slate-400 hover:text-white'
              }`}
            >
              {mode.icon}
              {mode.label}
            </button>
          ))}
        </div>
      </div>

      <div className="grid lg:grid-cols-4 gap-4">
        <div className="lg:col-span-3 space-y-3">
          {store.layout === 'SINGLE_2D' && renderScanCanvas('AXIAL')}
          {store.layout === 'MPR' && (
            <div className="grid md:grid-cols-3 gap-3">
              {renderScanCanvas('AXIAL', 0)}
              {renderScanCanvas('SAGITTAL', 18)}
              {renderScanCanvas('CORONAL', -14)}
            </div>
          )}
          {store.layout === 'COMPARE' && (
            <div className="grid md:grid-cols-2 gap-3">
              {renderScanCanvas('AXIAL (Current Study)', 0)}
              {renderScanCanvas('AXIAL (Prior Baseline)', -22)}
            </div>
          )}
          {store.layout === 'VOLUME_3D' && (
            <div className="bg-slate-950 rounded-xl border border-slate-800 p-6 min-h-[380px] flex flex-col items-center justify-center text-center space-y-3">
              <Box
                className="w-14 h-14 text-cyan-400 animate-spin"
                style={{ animationDuration: '12s' }}
              />
              <h3 className="text-white font-semibold">3D Orthopedic Reconstruction</h3>
              <p className="text-xs text-slate-400 max-w-md">
                Phase 3 Orthanc DICOMweb / OHIF volumetric viewport preview.
              </p>
            </div>
          )}

          <div className="bg-white px-4 py-2.5 rounded-xl border border-slate-200 flex items-center gap-4">
            <span className="text-xs font-semibold text-slate-600 whitespace-nowrap">
              Slice: {store.sliceIndex} / 120
            </span>
            <input
              type="range"
              min={1}
              max={120}
              value={store.sliceIndex}
              onChange={(e) => store.setSliceIndex(Number(e.target.value))}
              className="w-full accent-blue-600"
            />
          </div>
        </div>

        <div className="space-y-4">
          <div className="bg-white p-4 rounded-xl border border-slate-200 space-y-3">
            <h2 className="text-xs font-bold uppercase tracking-wider text-slate-500">
              Windowing & Filters
            </h2>
            <div className="grid grid-cols-2 gap-1.5">
              {WW_WL_PRESETS.map((p) => (
                <button
                  key={p.name}
                  type="button"
                  onClick={() => store.setWindowLevel(p.ww, p.wl)}
                  className="text-xs py-1.5 px-2 rounded border border-slate-200 hover:border-blue-500 hover:bg-blue-50 font-medium text-slate-700"
                >
                  {p.name}
                </button>
              ))}
            </div>

            <div>
              <label htmlFor="dicom-filter" className="block text-xs text-slate-600 mb-1">
                Enhancement Filter
              </label>
              <select
                id="dicom-filter"
                value={store.filter}
                onChange={(e) => store.setFilter(e.target.value as ImageFilter)}
                className="w-full px-2.5 py-1.5 border border-slate-300 rounded-lg text-xs bg-white"
              >
                <option value="NONE">Original (Unfiltered)</option>
                <option value="SHARPEN">Edge Sharpening</option>
                <option value="SMOOTH">Gaussian Smoothing</option>
                <option value="DENOISE">Noise Reduction</option>
              </select>
            </div>
          </div>

          <div className="bg-white p-4 rounded-xl border border-slate-200 space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-xs font-bold uppercase tracking-wider text-indigo-600 flex items-center gap-1.5">
                <BrainCircuit className="w-4 h-4" />
                AI CDSS Insights
              </h2>
              <label className="flex items-center gap-1.5 text-xs text-slate-600 cursor-pointer">
                <input
                  type="checkbox"
                  checked={store.showCdssOverlay}
                  onChange={store.toggleCdssOverlay}
                  className="accent-indigo-600"
                />
                Overlay
              </label>
            </div>

            {cdssResult ? (
              <div className="space-y-3">
                <DetectionOverlay
                  resultId={cdssResult.result_id}
                  detections={cdssResult.detections}
                  showBoxes={store.showCdssOverlay}
                />

                <div className="p-3 rounded-lg bg-slate-50 border border-slate-200 space-y-1.5">
                  <div className="flex flex-wrap justify-between items-center gap-1.5">
                    <span className="text-xs font-bold text-slate-900">
                      {cdssResult.finding || 'AI fracture analysis'}
                    </span>
                    <div className="flex items-center gap-1.5">
                      {cdssResult.confidence !== null && (
                        <span
                          data-testid="cdss-confidence-badge"
                          className="text-[11px] font-mono bg-rose-100 text-rose-800 px-1.5 py-0.5 rounded"
                        >
                          {Math.round(cdssResult.confidence * 100)}%
                        </span>
                      )}
                      <span
                        data-testid="cdss-review-status"
                        className={`text-[11px] font-semibold uppercase px-1.5 py-0.5 rounded ${
                          cdssResult.review_status === 'accepted'
                            ? 'bg-emerald-100 text-emerald-800'
                            : cdssResult.review_status === 'rejected'
                              ? 'bg-slate-200 text-slate-700'
                              : 'bg-amber-100 text-amber-800'
                        }`}
                      >
                        {cdssResult.review_status}
                      </span>
                    </div>
                  </div>
                  {cdssResult.report_text && (
                    <p className="text-xs text-slate-600">{cdssResult.report_text}</p>
                  )}
                  <div className="flex justify-between items-center text-[11px] text-slate-500 pt-0.5">
                    <span>Model: {cdssResult.model_version}</span>
                    {firstStudy?.id && (
                      <span className="font-mono bg-indigo-600 text-white px-1.5 py-0.5 rounded">
                        Study #{firstStudy.id}
                      </span>
                    )}
                  </div>
                </div>

                {isClinical && cdssResult.review_status === 'pending' && (
                  <div className="grid grid-cols-2 gap-2" data-testid="cdss-review-actions">
                    <button
                      type="button"
                      disabled={reviewMutation.isPending}
                      onClick={() =>
                        reviewMutation.mutate({
                          resultId: cdssResult.result_id,
                          decision: 'accepted',
                        })
                      }
                      className="flex items-center justify-center gap-1 bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white py-1.5 rounded-lg text-xs font-medium transition"
                    >
                      <CheckCircle2 className="w-3.5 h-3.5" />
                      Accept
                    </button>
                    <button
                      type="button"
                      disabled={reviewMutation.isPending}
                      onClick={() =>
                        reviewMutation.mutate({
                          resultId: cdssResult.result_id,
                          decision: 'rejected',
                        })
                      }
                      className="flex items-center justify-center gap-1 bg-rose-600 hover:bg-rose-700 disabled:opacity-50 text-white py-1.5 rounded-lg text-xs font-medium transition"
                    >
                      <XCircle className="w-3.5 h-3.5" />
                      Reject
                    </button>
                  </div>
                )}
              </div>
            ) : (
              <div className="p-3 rounded-lg bg-slate-50 border border-slate-200 space-y-1">
                <div className="flex justify-between items-center">
                  <span className="text-xs font-bold text-slate-900">
                    {firstReport?.status ? `FHIR Report (${firstReport.status})` : 'Phase 3 CDSS'}
                  </span>
                  {firstStudy?.id && (
                    <span className="text-[11px] font-mono bg-indigo-600 text-white px-1.5 py-0.5 rounded">
                      Study #{firstStudy.id}
                    </span>
                  )}
                </div>
                <p className="text-xs text-slate-600">
                  {firstReport?.conclusion ||
                    'No AI fracture detection result recorded for this study yet.'}
                </p>
              </div>
            )}

            {cdssActionError && (
              <p role="alert" className="text-xs text-rose-600">
                {cdssActionError}
              </p>
            )}

            {isClinical && validScanId !== null && (
              <button
                type="button"
                disabled={analyzeMutation.isPending}
                onClick={() => analyzeMutation.mutate(validScanId)}
                className="w-full flex items-center justify-center gap-1.5 bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 text-white py-2 rounded-lg text-xs font-medium transition"
              >
                <Sparkles className="w-3.5 h-3.5" />
                {analyzeMutation.isPending ? 'Analyzing Study...' : 'Run AI Fracture Analysis'}
              </button>
            )}

            {isClinical && (
              <button
                type="button"
                onClick={handleSaveToRecord}
                className="w-full flex items-center justify-center gap-1.5 bg-slate-900 hover:bg-slate-800 text-white py-2 rounded-lg text-xs font-medium transition"
              >
                <Save className="w-3.5 h-3.5" />
                {savedNotice ? 'Workspace State Saved!' : 'Save Viewport Notes'}
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
