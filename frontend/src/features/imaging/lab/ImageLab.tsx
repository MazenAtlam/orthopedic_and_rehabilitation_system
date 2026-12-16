import React, { useMemo, useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  AlertCircle,
  Box,
  Columns2,
  FlipHorizontal,
  Grid2x2,
  Info,
  Loader2,
  RotateCw,
  Save,
  Square,
  Trash2,
} from 'lucide-react';
import { extractApiError } from '../../../api/client';
import { imagingApi } from '../../../api/endpoints';
import type { Scan, ScanAnnotation } from '../../../types';
import {
  extractSlice,
  sliceCount,
  windowPresets,
  type FilterName,
  type Plane,
  type Point,
  type Volume,
} from './imageMath';
import { captureCanvases } from '../captureCanvases';
import { SliceCanvas } from './SliceCanvas';
import { INITIAL_VIEW, type Measurement, type Tool, type ViewState } from './measurements';
import { useVolume } from './useVolume';
import { Volume3D } from './Volume3D';

type Layout = 'single' | 'mpr' | 'filters' | '3d' | 'info';

const TOOLS: Array<{ id: Tool; label: string }> = [
  { id: 'pan', label: 'Pan / pick' },
  { id: 'distance', label: 'Distance' },
  { id: 'angle', label: 'Angle' },
  { id: 'area', label: 'Area (polygon)' },
  { id: 'rectangle', label: 'Rectangle' },
  { id: 'ellipse', label: 'Ellipse' },
  { id: 'freehand', label: 'Freehand' },
  { id: 'arrow', label: 'Arrow' },
];

const FILTERS: Array<{ id: FilterName; label: string }> = [
  { id: 'none', label: 'Original' },
  { id: 'sharpen', label: 'Sharpen (unsharp σ2, ×1)' },
  { id: 'smooth', label: 'Smooth (Gaussian σ1)' },
  { id: 'denoise', label: 'Denoise (median 3×3)' },
];

const TOOL_TO_TYPE: Record<Measurement['tool'], ScanAnnotation['type']> = {
  distance: 'length',
  angle: 'angle',
  area: 'area',
  rectangle: 'rectangle',
  ellipse: 'ellipse',
  freehand: 'freehand',
  arrow: 'arrow',
};
const TYPE_TO_TOOL = Object.fromEntries(
  Object.entries(TOOL_TO_TYPE).map(([tool, type]) => [type, tool]),
) as Record<string, Measurement['tool']>;

/** Saved annotations that carry lab geometry become drawable measurements. */
function fromAnnotation(a: ScanAnnotation): Measurement | null {
  const d = a.data ?? {};
  const tool = TYPE_TO_TOOL[a.type];
  if (!tool || !Array.isArray(d.points) || typeof d.plane !== 'string') return null;
  return {
    key: `a${a.annotation_id}`,
    annotationId: a.annotation_id,
    tool,
    points: d.points as Point[],
    plane: d.plane as Plane,
    slice: Number(d.slice ?? 0),
    value: typeof d.value === 'number' ? d.value : null,
    unit: typeof d.unit === 'string' ? d.unit : '',
    label: typeof d.label === 'string' ? d.label : '',
    note: a.note,
  };
}

const btn = (active: boolean) =>
  `flex items-center gap-1 px-2.5 py-1 rounded border text-xs ${
    active
      ? 'bg-cyan-600 border-cyan-600 text-white'
      : 'border-slate-600 text-slate-200 hover:border-slate-400'
  }`;

/**
 * Image lab: a scientific viewer next to OHIF. Window/level presets, zoom, pan,
 * rotate/flip, slice scrolling, MPR (axial/coronal/sagittal), F20 enhancement
 * filters with side-by-side comparison, mm-calibrated measurements saved on the
 * study, GPU 3D rendering, and the DICOM hierarchy, metadata and QC report.
 */
export const ImageLab: React.FC<{ scan: Scan; canAnnotate: boolean; compact?: boolean }> = ({
  scan,
  canAnnotate,
  compact = false,
}) => {
  const volumeQuery = useVolume(scan.scan_id);
  if (volumeQuery.isLoading) {
    return (
      <p className="flex items-center gap-2 text-xs text-slate-400 p-6">
        <Loader2 className="w-4 h-4 animate-spin" /> Loading the study into the image lab...
      </p>
    );
  }
  if (volumeQuery.isError || !volumeQuery.data) {
    return (
      <div role="alert" className="flex items-start gap-2 text-xs text-rose-300 p-6">
        <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
        {extractApiError(volumeQuery.error, 'The study could not be loaded into the image lab.')}
      </div>
    );
  }
  return (
    <LabWorkspace
      scan={scan}
      volume={volumeQuery.data}
      canAnnotate={canAnnotate}
      compact={compact}
    />
  );
};

const LabWorkspace: React.FC<{
  scan: Scan;
  volume: Volume;
  canAnnotate: boolean;
  compact: boolean;
}> = ({ scan, volume, canAnnotate, compact }) => {
  const queryClient = useQueryClient();
  const { meta } = volume;
  const presets = useMemo(() => windowPresets(meta), [meta]);
  const [layout, setLayout] = useState<Layout>('single');
  const [plane, setPlane] = useState<Plane>('axial');
  const [index, setIndex] = useState<Record<Plane, number>>({
    axial: Math.floor(meta.dimensions.slices / 2),
    coronal: Math.floor(meta.dimensions.rows / 2),
    sagittal: Math.floor(meta.dimensions.columns / 2),
  });
  const [center, setCenter] = useState(presets[0].center);
  const [width, setWidth] = useState(presets[0].width);
  const [filter, setFilter] = useState<FilterName>('none');
  const [tool, setTool] = useState<Tool>('pan');
  const [views, setViews] = useState<Record<string, ViewState>>({});
  const [drafts, setDrafts] = useState<Measurement[]>([]);
  const [selectedKey, setSelectedKey] = useState<string | null>(null);
  const [noteDraft, setNoteDraft] = useState('');

  const annotationsQuery = useQuery({
    queryKey: ['annotations', scan.scan_id],
    queryFn: async () => (await imagingApi.listAnnotations(scan.scan_id)).data,
  });
  const saved = useMemo(
    () =>
      (annotationsQuery.data ?? []).map(fromAnnotation).filter((m): m is Measurement => m !== null),
    [annotationsQuery.data],
  );
  const all = [...saved, ...drafts];
  const selected = all.find((m) => m.key === selectedKey) ?? null;

  const invalidate = () =>
    queryClient.invalidateQueries({ queryKey: ['annotations', scan.scan_id] });
  const saveMutation = useMutation({
    mutationFn: (m: Measurement) =>
      imagingApi.saveAnnotation(scan.scan_id, {
        type: TOOL_TO_TYPE[m.tool],
        data: {
          points: m.points,
          plane: m.plane,
          slice: m.slice,
          value: m.value,
          unit: m.unit,
          label: m.label,
          study_uid: meta.study?.study_uid ?? scan.study_uid,
          series_uid: meta.series?.find((s) => s.shown)?.series_uid ?? null,
          sop_instance_uid:
            m.plane === 'axial' ? (meta.instances?.[m.slice]?.sop_instance_uid ?? null) : null,
        },
        note: noteDraft.trim() || null,
      }),
    onSuccess: (_r, m) => {
      setDrafts((d) => d.filter((x) => x.key !== m.key));
      setSelectedKey(null);
      setNoteDraft('');
      invalidate();
    },
  });
  const deleteMutation = useMutation({
    mutationFn: (id: number) => imagingApi.deleteAnnotation(id),
    onSuccess: () => {
      setSelectedKey(null);
      invalidate();
    },
  });
  const noteMutation = useMutation({
    mutationFn: ({ id, note }: { id: number; note: string }) =>
      imagingApi.updateAnnotation(id, note || null),
    onSuccess: invalidate,
  });

  const captureRef = useRef<HTMLDivElement>(null);
  const [keyTitle, setKeyTitle] = useState('');
  const keyImageMutation = useMutation({
    mutationFn: () => {
      const image = captureCanvases(captureRef.current);
      if (!image) throw new Error('Nothing to capture: open the 2D, MPR or filter view.');
      return imagingApi.saveKeyImage(scan.scan_id, {
        image,
        title: keyTitle.trim() || undefined,
        note: noteDraft.trim() || null,
      });
    },
    onSuccess: () => {
      setKeyTitle('');
      queryClient.invalidateQueries({ queryKey: ['key-images', scan.scan_id] });
    },
  });

  const viewFor = (key: string) => views[key] ?? INITIAL_VIEW;
  const setViewFor = (key: string) => (v: ViewState) => setViews((prev) => ({ ...prev, [key]: v }));
  const resetViews = () => setViews({});

  const addMeasurement = (p: Plane) => (m: Omit<Measurement, 'key' | 'plane' | 'slice'>) => {
    const key = `d${Date.now()}`;
    setDrafts((d) => [...d, { ...m, key, plane: p, slice: index[p] }]);
    setSelectedKey(key);
    setNoteDraft('');
  };

  const canvasFor = (
    p: Plane,
    opts: { filterOverride?: FilterName; label?: string; height?: string; key?: string } = {},
  ) => {
    const slice = extractSlice(volume, p, index[p]);
    const viewKey = opts.key ?? p;
    // Crosshair: where the other two planes cut this one.
    const cross: Point | null =
      layout === 'mpr'
        ? p === 'axial'
          ? [index.sagittal, index.coronal]
          : p === 'coronal'
            ? [index.sagittal, meta.dimensions.slices - 1 - index.axial]
            : [index.coronal, meta.dimensions.slices - 1 - index.axial]
        : null;
    return (
      <SliceCanvas
        key={viewKey}
        slice={slice}
        center={center}
        width={width}
        filter={opts.filterOverride ?? filter}
        view={viewFor(viewKey)}
        onViewChange={setViewFor(viewKey)}
        tool={tool}
        measurements={all.filter((m) => m.plane === p && m.slice === index[p])}
        onMeasure={canAnnotate ? addMeasurement(p) : undefined}
        spacingKnown={meta.display.spacing_known}
        crosshair={cross}
        selectedKey={selectedKey}
        label={opts.label ?? `${p} ${index[p] + 1}/${sliceCount(meta, p)}`}
        heightClass={opts.height}
        onPick={
          layout === 'mpr'
            ? ([x, y]) => {
                const z = meta.dimensions.slices - 1 - Math.round(y);
                if (p === 'axial')
                  setIndex((i) => ({ ...i, sagittal: Math.round(x), coronal: Math.round(y) }));
                if (p === 'coronal') setIndex((i) => ({ ...i, sagittal: Math.round(x), axial: z }));
                if (p === 'sagittal') setIndex((i) => ({ ...i, coronal: Math.round(x), axial: z }));
              }
            : undefined
        }
      />
    );
  };

  const sliceSlider = (p: Plane) =>
    sliceCount(meta, p) > 1 && (
      <label className="flex items-center gap-2 text-[11px] text-slate-300">
        <span className="w-16 capitalize">{p}</span>
        <input
          type="range"
          aria-label={`${p} slice`}
          min={0}
          max={sliceCount(meta, p) - 1}
          value={index[p]}
          onChange={(e) => setIndex((i) => ({ ...i, [p]: Number(e.target.value) }))}
          className="flex-1 accent-cyan-500"
        />
        <span className="w-14 text-right font-mono">
          {index[p] + 1}/{sliceCount(meta, p)}
        </span>
      </label>
    );

  const layouts: Array<{ id: Layout; label: string; icon: React.ReactNode; show: boolean }> = [
    { id: 'single', label: '2D', icon: <Square className="w-3.5 h-3.5" />, show: true },
    { id: 'mpr', label: 'MPR', icon: <Grid2x2 className="w-3.5 h-3.5" />, show: meta.is_volume },
    {
      id: 'filters',
      label: 'Compare filters',
      icon: <Columns2 className="w-3.5 h-3.5" />,
      show: true,
    },
    { id: '3d', label: '3D', icon: <Box className="w-3.5 h-3.5" />, show: meta.is_volume },
    {
      id: 'info',
      label: 'DICOM info & QC',
      icon: <Info className="w-3.5 h-3.5" />,
      show: !compact,
    },
  ];

  return (
    <div className="space-y-3 text-slate-100" data-testid="image-lab">
      <div className="flex flex-wrap items-center gap-1.5">
        {layouts
          .filter((l) => l.show)
          .map((l) => (
            <button
              key={l.id}
              type="button"
              aria-pressed={layout === l.id}
              onClick={() => setLayout(l.id)}
              className={btn(layout === l.id)}
            >
              {l.icon}
              {l.label}
            </button>
          ))}
      </div>

      {layout !== '3d' && layout !== 'info' && (
        <div className="grid sm:grid-cols-2 gap-2 text-[11px]">
          <div className="flex flex-wrap items-center gap-1.5">
            <select
              aria-label="Window preset"
              onChange={(e) => {
                const preset = presets[Number(e.target.value)];
                setCenter(preset.center);
                setWidth(preset.width);
              }}
              className="bg-slate-800 border border-slate-600 rounded px-2 py-1"
            >
              {presets.map((p, i) => (
                <option key={p.label} value={i}>
                  {p.label}
                </option>
              ))}
            </select>
            <label className="flex items-center gap-1">
              W
              <input
                type="range"
                aria-label="Window width"
                min={1}
                max={Math.max(2, meta.display.value_max - meta.display.value_min)}
                value={width}
                onChange={(e) => setWidth(Number(e.target.value))}
                className="w-20 accent-cyan-500"
              />
            </label>
            <label className="flex items-center gap-1">
              L
              <input
                type="range"
                aria-label="Window level"
                min={meta.display.value_min}
                max={meta.display.value_max}
                value={center}
                onChange={(e) => setCenter(Number(e.target.value))}
                className="w-20 accent-cyan-500"
              />
            </label>
            {layout !== 'filters' && (
              <select
                aria-label="Enhancement filter"
                value={filter}
                onChange={(e) => setFilter(e.target.value as FilterName)}
                className="bg-slate-800 border border-slate-600 rounded px-2 py-1"
              >
                {FILTERS.map((f) => (
                  <option key={f.id} value={f.id}>
                    {f.label}
                  </option>
                ))}
              </select>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-1.5 sm:justify-end">
            {layout === 'single' && meta.is_volume && (
              <select
                aria-label="Plane"
                value={plane}
                onChange={(e) => setPlane(e.target.value as Plane)}
                className="bg-slate-800 border border-slate-600 rounded px-2 py-1"
              >
                <option value="axial">Axial</option>
                <option value="coronal">Coronal</option>
                <option value="sagittal">Sagittal</option>
              </select>
            )}
            <button
              type="button"
              title="Rotate 90°"
              aria-label="Rotate 90 degrees"
              onClick={() =>
                setViews((prev) => {
                  const next = { ...prev };
                  for (const k of [plane, 'axial', 'coronal', 'sagittal', 'orig', 'proc']) {
                    const v = prev[k] ?? INITIAL_VIEW;
                    next[k] = {
                      ...v,
                      rotation: ((v.rotation + 90) % 360) as ViewState['rotation'],
                    };
                  }
                  return next;
                })
              }
              className={btn(false)}
            >
              <RotateCw className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              title="Flip horizontally"
              aria-label="Flip horizontally"
              onClick={() =>
                setViews((prev) => {
                  const next = { ...prev };
                  for (const k of [plane, 'axial', 'coronal', 'sagittal', 'orig', 'proc']) {
                    const v = prev[k] ?? INITIAL_VIEW;
                    next[k] = { ...v, flip: !v.flip };
                  }
                  return next;
                })
              }
              className={btn(false)}
            >
              <FlipHorizontal className="w-3.5 h-3.5" />
            </button>
            <button type="button" onClick={resetViews} className={btn(false)}>
              Reset
            </button>
          </div>
          {canAnnotate && (
            <div
              className="sm:col-span-2 flex flex-wrap gap-1.5"
              role="toolbar"
              aria-label="Measurement tools"
            >
              {TOOLS.map((t) => (
                <button
                  key={t.id}
                  type="button"
                  aria-pressed={tool === t.id}
                  onClick={() => setTool(t.id)}
                  className={btn(tool === t.id)}
                >
                  {t.label}
                </button>
              ))}
            </div>
          )}
        </div>
      )}

      <div ref={captureRef}>
        {layout === 'single' && (
          <div className="space-y-2">
            {canvasFor(meta.is_volume ? plane : 'axial', {
              height: compact ? 'h-[340px]' : 'h-[440px]',
            })}
            {sliceSlider(meta.is_volume ? plane : 'axial')}
          </div>
        )}

        {layout === 'mpr' && (
          <div className="space-y-2">
            <div className="grid md:grid-cols-3 gap-2">
              {(['axial', 'coronal', 'sagittal'] as Plane[]).map((p) => (
                <div key={p}>{canvasFor(p, { height: 'h-[260px]' })}</div>
              ))}
            </div>
            {(['axial', 'coronal', 'sagittal'] as Plane[]).map((p) => (
              <React.Fragment key={p}>{sliceSlider(p)}</React.Fragment>
            ))}
            <p className="text-[11px] text-slate-400">
              With the Pan / pick tool, click a point in any plane to move the other two planes
              there.
            </p>
          </div>
        )}

        {layout === 'filters' && (
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-2 text-[11px]">
              <span className="text-slate-300">Processed view:</span>
              {FILTERS.filter((f) => f.id !== 'none').map((f) => (
                <button
                  key={f.id}
                  type="button"
                  aria-pressed={filter === f.id}
                  onClick={() => setFilter(f.id)}
                  className={btn(filter === f.id)}
                >
                  {f.label}
                </button>
              ))}
            </div>
            <div className="grid md:grid-cols-2 gap-2">
              {canvasFor(meta.is_volume ? plane : 'axial', {
                filterOverride: 'none',
                label: 'Original',
                height: 'h-[340px]',
                key: 'orig',
              })}
              {canvasFor(meta.is_volume ? plane : 'axial', {
                filterOverride: filter === 'none' ? 'sharpen' : filter,
                label: FILTERS.find((f) => f.id === (filter === 'none' ? 'sharpen' : filter))
                  ?.label,
                height: 'h-[340px]',
                key: 'proc',
              })}
            </div>
            {sliceSlider(meta.is_volume ? plane : 'axial')}
            <p className="text-[11px] text-slate-400">
              Filters change only the display. The stored study and the AI analysis always use the
              original image.
            </p>
          </div>
        )}
      </div>

      {canAnnotate && (layout === 'single' || layout === 'mpr' || layout === 'filters') && (
        <div
          className="flex flex-wrap items-center gap-1.5 bg-slate-900 border border-slate-700 rounded-lg p-2"
          data-testid="save-key-image"
        >
          <input
            aria-label="Annotated image title"
            placeholder="Title for the record (optional)"
            value={keyTitle}
            maxLength={150}
            onChange={(e) => setKeyTitle(e.target.value)}
            className="flex-1 min-w-[10rem] bg-slate-800 border border-slate-600 rounded px-2 py-1 text-[11px]"
          />
          <button
            type="button"
            disabled={keyImageMutation.isPending}
            onClick={() => keyImageMutation.mutate()}
            className="flex items-center gap-1 bg-cyan-600 hover:bg-cyan-700 disabled:opacity-60 text-white px-2.5 py-1 rounded text-[11px] font-medium"
          >
            <Save className="w-3.5 h-3.5" />
            {keyImageMutation.isPending ? 'Saving…' : 'Save annotated image to record'}
          </button>
          {keyImageMutation.isSuccess && (
            <span className="text-[11px] text-emerald-400">Saved to the patient record.</span>
          )}
          {keyImageMutation.isError && (
            <span role="alert" className="text-[11px] text-rose-400">
              {extractApiError(keyImageMutation.error, 'The image could not be saved.')}
            </span>
          )}
        </div>
      )}

      {layout === '3d' && <Volume3D volume={volume} />}
      {layout === 'info' && <DicomInfo scan={scan} volume={volume} canSeeQc={canAnnotate} />}

      {layout !== '3d' && layout !== 'info' && all.length > 0 && (
        <div className="bg-slate-900 border border-slate-700 rounded-lg p-2 space-y-1.5">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-400">
            Measurements
          </p>
          <ul className="space-y-1">
            {all.map((m) => (
              <li key={m.key}>
                <button
                  type="button"
                  onClick={() => {
                    setSelectedKey(m.key);
                    setNoteDraft(m.note ?? '');
                    setIndex((i) => ({ ...i, [m.plane]: m.slice }));
                    if (layout === 'single') setPlane(m.plane);
                  }}
                  className={`w-full text-left text-[11px] px-2 py-1 rounded ${
                    m.key === selectedKey ? 'bg-pink-900/40' : 'hover:bg-slate-800'
                  }`}
                >
                  <span className="font-semibold">{m.label || m.tool}</span>{' '}
                  <span className="text-slate-400">
                    {m.tool} • {m.plane} {m.slice + 1}
                    {m.annotationId ? ' • saved' : ' • not saved'}
                    {m.note ? ` • ${m.note}` : ''}
                  </span>
                </button>
              </li>
            ))}
          </ul>
          {selected && canAnnotate && (
            <div className="flex flex-wrap items-center gap-1.5 pt-1 border-t border-slate-700">
              <input
                aria-label="Measurement note"
                placeholder="Note (optional)"
                value={noteDraft}
                maxLength={2000}
                onChange={(e) => setNoteDraft(e.target.value)}
                className="flex-1 min-w-[10rem] bg-slate-800 border border-slate-600 rounded px-2 py-1 text-[11px]"
              />
              {selected.annotationId ? (
                <>
                  <button
                    type="button"
                    onClick={() =>
                      noteMutation.mutate({ id: selected.annotationId!, note: noteDraft })
                    }
                    className={btn(false)}
                  >
                    <Save className="w-3.5 h-3.5" /> Update note
                  </button>
                  <button
                    type="button"
                    onClick={() => deleteMutation.mutate(selected.annotationId!)}
                    className="flex items-center gap-1 px-2.5 py-1 rounded border border-rose-500 text-rose-300 text-xs"
                  >
                    <Trash2 className="w-3.5 h-3.5" /> Delete
                  </button>
                </>
              ) : (
                <>
                  <button
                    type="button"
                    onClick={() => saveMutation.mutate(selected)}
                    className={btn(true)}
                  >
                    <Save className="w-3.5 h-3.5" /> Save to study
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setDrafts((d) => d.filter((x) => x.key !== selected.key));
                      setSelectedKey(null);
                    }}
                    className={btn(false)}
                  >
                    Discard
                  </button>
                </>
              )}
            </div>
          )}
          {(saveMutation.error || deleteMutation.error || noteMutation.error) && (
            <p role="alert" className="text-[11px] text-rose-300">
              {extractApiError(
                saveMutation.error || deleteMutation.error || noteMutation.error,
                'The change was not saved.',
              )}
            </p>
          )}
        </div>
      )}
    </div>
  );
};

const Row: React.FC<{ label: string; value: unknown }> = ({ label, value }) =>
  value === null || value === undefined || value === '' ? null : (
    <div className="flex justify-between gap-3 text-[11px] py-0.5 border-b border-slate-800">
      <dt className="text-slate-400">{label}</dt>
      <dd className="text-slate-100 text-right break-all">{String(value)}</dd>
    </div>
  );

/** 4.27 / 4.28: DICOM hierarchy and metadata; B2.6 quality control. */
const DicomInfo: React.FC<{ scan: Scan; volume: Volume; canSeeQc: boolean }> = ({
  scan,
  volume,
  canSeeQc,
}) => {
  const { meta } = volume;
  const qcQuery = useQuery({
    queryKey: ['qc', scan.scan_id],
    queryFn: async () => (await imagingApi.getQc(scan.scan_id)).data,
    enabled: canSeeQc,
  });
  const qc = qcQuery.data;
  return (
    <div className="grid md:grid-cols-2 gap-3">
      <div className="space-y-3">
        <section
          aria-label="DICOM hierarchy"
          className="bg-slate-900 border border-slate-700 rounded-lg p-3"
        >
          <p className="text-[11px] font-semibold uppercase tracking-wide text-cyan-300 mb-1">
            Patient → Study → Series → Instance
          </p>
          <ul className="text-[11px] space-y-0.5 font-mono">
            <li>
              Patient {meta.patient?.patient_id ?? '—'} ({meta.patient?.sex ?? '?'})
            </li>
            <li className="pl-3">Study {String(meta.study?.study_uid ?? scan.study_uid)}</li>
            {(meta.series ?? []).map((s) => (
              <li key={String(s.series_uid)} className="pl-6">
                Series {String(s.series_number ?? '?')} • {String(s.modality ?? '')} •{' '}
                {String(s.instance_count)} images
                {s.shown ? ' (shown)' : ''}
              </li>
            ))}
            <li className="pl-9 text-slate-400">
              {meta.instances?.length ?? 0} instances in the lab volume
            </li>
          </ul>
        </section>
        <dl className="bg-slate-900 border border-slate-700 rounded-lg p-3">
          <Row label="Modality" value={meta.modality} />
          <Row label="Body part" value={scan.body_part} />
          <Row label="Study date" value={meta.study?.study_date} />
          <Row label="Accession number" value={meta.study?.accession_number} />
          <Row label="Description" value={meta.study?.description} />
          <Row
            label="Matrix"
            value={`${meta.dimensions.columns} × ${meta.dimensions.rows} × ${meta.dimensions.slices}`}
          />
          <Row
            label="Voxel spacing (mm)"
            value={`${meta.spacing_mm.column.toFixed(2)} × ${meta.spacing_mm.row.toFixed(2)} × ${meta.spacing_mm.slice.toFixed(2)}`}
          />
          <Row
            label="Value range"
            value={`${meta.display.value_min.toFixed(0)} to ${meta.display.value_max.toFixed(0)} ${meta.display.units}`}
          />
          {Object.entries(meta.acquisition ?? {}).map(([k, v]) => (
            <Row key={k} label={k.replace(/_/g, ' ')} value={v} />
          ))}
          {Object.entries(meta.equipment ?? {}).map(([k, v]) => (
            <Row key={k} label={k} value={v} />
          ))}
        </dl>
      </div>
      {canSeeQc && (
        <section
          aria-label="DICOM quality control"
          className="bg-slate-900 border border-slate-700 rounded-lg p-3 space-y-2"
        >
          <p className="text-[11px] font-semibold uppercase tracking-wide text-cyan-300">
            Quality control
          </p>
          {qcQuery.isLoading && <p className="text-[11px] text-slate-400">Checking...</p>}
          {qc && (
            <>
              <p
                className={`text-sm font-semibold ${
                  qc.status === 'pass'
                    ? 'text-emerald-300'
                    : qc.status === 'warn'
                      ? 'text-amber-300'
                      : 'text-rose-300'
                }`}
              >
                {qc.status === 'pass' ? 'Passed' : qc.status === 'warn' ? 'Warnings' : 'Failed'} •{' '}
                {qc.checked_instances} images checked
              </p>
              <ul className="space-y-1 text-[11px]">
                {qc.issues.length === 0 && <li className="text-slate-300">No problems found.</li>}
                {qc.issues.map((i) => (
                  <li
                    key={i.code}
                    className={
                      i.level === 'error'
                        ? 'text-rose-300'
                        : i.level === 'warning'
                          ? 'text-amber-300'
                          : 'text-slate-300'
                    }
                  >
                    {i.level.toUpperCase()}: {i.message}
                  </li>
                ))}
              </ul>
            </>
          )}
        </section>
      )}
      {canSeeQc && <BonePanel scanId={scan.scan_id} />}
    </div>
  );
};

/** Bone segmentation (B2.1) and STL 3D-model export (B2.2). */
const BonePanel: React.FC<{ scanId: number }> = ({ scanId }) => {
  const seg = useMutation({
    mutationFn: async () => (await imagingApi.segmentation(scanId)).data,
  });
  const stl = useMutation({
    mutationFn: async () => {
      const blob = (await imagingApi.boneStl(scanId)).data;
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = `scan-${scanId}-bone.stl`;
      link.click();
      URL.revokeObjectURL(url);
    },
  });
  const r = seg.data;
  return (
    <section
      aria-label="Bone segmentation"
      className="bg-slate-900 border border-slate-700 rounded-lg p-3 space-y-2 md:col-span-2"
    >
      <p className="text-[11px] font-semibold uppercase tracking-wide text-cyan-300">
        Bone segmentation & 3D model
      </p>
      <div className="flex gap-2">
        <button type="button" className={btn(false)} onClick={() => seg.mutate()}>
          {seg.isPending ? 'Segmenting...' : 'Segment bone'}
        </button>
        <button type="button" className={btn(false)} onClick={() => stl.mutate()}>
          {stl.isPending ? 'Building...' : 'Download STL'}
        </button>
      </div>
      {(seg.isError || stl.isError) && (
        <p className="text-[11px] text-rose-300">Segmentation failed for this study.</p>
      )}
      {r && (
        <p className="text-[11px] text-slate-300">
          Rule: {r.threshold_rule} (threshold {r.threshold}). Bone volume {r.bone_volume_ml} mL (
          {(r.bone_fraction * 100).toFixed(1)}% of voxels) on {r.slices_with_bone} slices;{' '}
          {r.noise_voxels_removed} isolated noise voxels removed.
        </p>
      )}
    </section>
  );
};
