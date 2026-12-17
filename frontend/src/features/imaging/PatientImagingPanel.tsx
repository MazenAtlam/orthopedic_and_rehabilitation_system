import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertCircle, Columns2, Plus, Scan as ScanIcon, Trash2 } from 'lucide-react';
import { extractApiError } from '../../api/client';
import { imagingApi } from '../../api/endpoints';
import { usePermissions } from '../../hooks/usePermissions';
import type { Scan } from '../../types';
import { formatDate } from '../../utils/formatters';
import { AnnotationsPanel } from './AnnotationsPanel';
import { CdssResultPanel } from './CdssResultPanel';
import { KeyImagesPanel } from './KeyImagesPanel';
import { ScanUploadForm } from './ScanUploadForm';
import { OhifCompareLink, ViewerFrame } from './ViewerFrame';
import { ImageLab } from './lab/ImageLab';

interface PatientImagingPanelProps {
  patientId: number;
  title?: string;
}

const studyLabel = (scan: Scan) =>
  `${scan.modality ?? 'Study'} • ${scan.body_part ?? 'Unspecified'} • ${
    scan.study_date ? formatDate(scan.study_date) : formatDate(scan.uploaded_at)
  }`;

/**
 * F21 viewer on the DICOM page (staff: any patient, patient: own),
 * with the F24 CDSS panel, B2 measurements/notes and B3 side-by-side comparison.
 */
export const PatientImagingPanel: React.FC<PatientImagingPanelProps> = ({
  patientId,
  title = 'Imaging & AI Decision Support',
}) => {
  const { isClinical, isDoctor } = usePermissions();
  const queryClient = useQueryClient();
  const [confirmRemoveId, setConfirmRemoveId] = useState<number | null>(null);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [compareId, setCompareId] = useState<number | null>(null);
  const [compareMode, setCompareMode] = useState(false);
  const [showUpload, setShowUpload] = useState(false);
  const [viewerTab, setViewerTab] = useState<'ohif' | 'lab'>('ohif');

  const scansQuery = useQuery({
    queryKey: ['scans', patientId],
    queryFn: async () => (await imagingApi.listScans(patientId)).data,
  });

  const removeMutation = useMutation({
    mutationFn: (scanId: number) => imagingApi.removeScan(scanId),
    onSuccess: (_response, scanId) => {
      setConfirmRemoveId(null);
      if (selectedId === scanId) setSelectedId(null);
      if (compareId === scanId) setCompareId(null);
      queryClient.setQueryData<Scan[]>(['scans', patientId], (old) =>
        (old ?? []).filter((s) => s.scan_id !== scanId),
      );
      queryClient.invalidateQueries({ queryKey: ['scans', patientId] });
    },
  });

  const scans = [...(scansQuery.data ?? [])].sort((a, b) =>
    (b.study_date ?? b.uploaded_at).localeCompare(a.study_date ?? a.uploaded_at),
  );
  const primary = scans.find((s) => s.scan_id === selectedId) ?? scans[0] ?? null;
  const others = scans.filter((s) => s.scan_id !== primary?.scan_id);
  const secondary = compareMode
    ? (others.find((s) => s.scan_id === compareId) ?? others[0] ?? null)
    : null;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-lg font-bold text-slate-900 flex items-center gap-2">
          <ScanIcon className="w-5 h-5 text-blue-600" />
          {title}
        </h2>
        <div className="flex items-center gap-2">
          {scans.length > 1 && (
            <button
              type="button"
              aria-pressed={compareMode}
              onClick={() => setCompareMode((v) => !v)}
              className={`flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-medium border transition ${
                compareMode
                  ? 'bg-indigo-600 text-white border-indigo-600'
                  : 'bg-white text-slate-700 border-slate-300 hover:border-indigo-500'
              }`}
            >
              <Columns2 className="w-4 h-4" />
              Compare Studies
            </button>
          )}
          {isClinical && !showUpload && (
            <button
              type="button"
              onClick={() => setShowUpload(true)}
              className="flex items-center gap-1.5 bg-blue-600 hover:bg-blue-700 text-white px-3 py-2 rounded-lg text-xs font-medium"
            >
              <Plus className="w-4 h-4" />
              Upload DICOM
            </button>
          )}
        </div>
      </div>

      {isClinical && showUpload && (
        <ScanUploadForm
          patientId={patientId}
          onCancel={() => setShowUpload(false)}
          onUploaded={(scan) => {
            setShowUpload(false);
            setSelectedId(scan.scan_id);
          }}
        />
      )}

      {scansQuery.isError && (
        <div
          role="alert"
          className="flex items-center gap-2 rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-700"
        >
          <AlertCircle className="w-4 h-4 shrink-0" />
          {extractApiError(scansQuery.error, 'Could not load imaging studies.')}
        </div>
      )}

      {scansQuery.isLoading ? (
        <p className="text-sm text-slate-500">Loading imaging studies...</p>
      ) : scans.length === 0 && !scansQuery.isError ? (
        <div className="bg-white rounded-xl border border-dashed border-slate-300 p-8 text-center text-sm text-slate-500">
          No imaging studies on file.
          {isClinical && ' Upload a DICOM study to start.'}
        </div>
      ) : primary ? (
        // C3: left column = studies list, then Measurements & Notes.
        //     right column = OHIF viewer on top, AI Decision Support below it.
        <div className="grid lg:grid-cols-4 gap-4 items-start">
          <div className="space-y-4">
            <aside className="space-y-2" aria-label="Imaging studies">
              <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                Studies ({scans.length})
              </p>
              <ul className="space-y-1.5">
                {scans.map((scan) => {
                  const isPrimary = scan.scan_id === primary.scan_id;
                  const isSecondary = scan.scan_id === secondary?.scan_id;
                  const confirming = confirmRemoveId === scan.scan_id;
                  return (
                    <li key={scan.scan_id} className="relative">
                      <button
                        type="button"
                        aria-current={isPrimary ? 'true' : undefined}
                        onClick={() => {
                          if (compareMode && !isPrimary) setCompareId(scan.scan_id);
                          else setSelectedId(scan.scan_id);
                        }}
                        className={`w-full text-left px-3 py-2 rounded-lg border text-xs transition ${
                          isDoctor ? 'pr-9' : ''
                        } ${
                          isPrimary
                            ? 'border-blue-500 bg-blue-50 text-blue-900'
                            : isSecondary
                              ? 'border-indigo-400 bg-indigo-50 text-indigo-900'
                              : 'border-slate-200 bg-white text-slate-700 hover:border-slate-400'
                        }`}
                      >
                        <span className="font-semibold block">{studyLabel(scan)}</span>
                        <span className="text-[10px] text-slate-500">
                          Study #{scan.scan_id}
                          {isPrimary && compareMode ? ' • Current' : ''}
                          {isSecondary ? ' • Comparison' : ''}
                        </span>
                      </button>
                      {isDoctor && !confirming && (
                        <button
                          type="button"
                          aria-label={`Remove study #${scan.scan_id}`}
                          title="Remove study"
                          onClick={() => {
                            removeMutation.reset();
                            setConfirmRemoveId(scan.scan_id);
                          }}
                          className="absolute top-2 right-2 p-1 rounded text-slate-400 hover:text-rose-600 hover:bg-rose-50"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      )}
                      {confirming && (
                        <div
                          role="alertdialog"
                          aria-label={`Confirm removing study #${scan.scan_id}`}
                          className="mt-1 rounded-lg border border-rose-200 bg-rose-50 p-2 text-[11px] text-rose-800 space-y-1.5"
                        >
                          <p>
                            Remove this study from the patient record? It disappears from lists and
                            the viewer; the PACS original and audit trail are kept.
                          </p>
                          <div className="flex gap-1.5">
                            <button
                              type="button"
                              disabled={removeMutation.isPending}
                              onClick={() => removeMutation.mutate(scan.scan_id)}
                              className="px-2.5 py-1 rounded bg-rose-600 text-white font-medium hover:bg-rose-700 disabled:opacity-60"
                            >
                              {removeMutation.isPending ? 'Removing...' : 'Remove'}
                            </button>
                            <button
                              type="button"
                              onClick={() => setConfirmRemoveId(null)}
                              className="px-2.5 py-1 rounded border border-rose-200 bg-white hover:bg-rose-100"
                            >
                              Cancel
                            </button>
                          </div>
                          {removeMutation.isError && (
                            <p role="alert">
                              {extractApiError(removeMutation.error, 'Could not remove the study.')}
                            </p>
                          )}
                        </div>
                      )}
                    </li>
                  );
                })}
              </ul>
              {compareMode && (
                <p className="text-[11px] text-slate-500">
                  Click another study to change the comparison image.
                </p>
              )}
            </aside>
            <AnnotationsPanel scanId={primary.scan_id} canAnnotate={isClinical} />
            <KeyImagesPanel scanId={primary.scan_id} canManage={isClinical} />
          </div>

          <div className="lg:col-span-3 space-y-4">
            <div role="tablist" aria-label="Viewer" className="flex gap-1">
              {(
                [
                  ['ohif', 'OHIF viewer'],
                  ['lab', 'Image lab: MPR, 3D, filters, measurements'],
                ] as const
              ).map(([id, label]) => (
                <button
                  key={id}
                  type="button"
                  role="tab"
                  aria-selected={viewerTab === id}
                  onClick={() => setViewerTab(id)}
                  className={`px-3 py-1.5 rounded-t-lg text-xs font-medium border-b-2 ${
                    viewerTab === id
                      ? 'border-blue-600 text-blue-700 bg-white'
                      : 'border-transparent text-slate-500 hover:text-slate-800'
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
            {viewerTab === 'ohif' ? (
              secondary ? (
                <div className="grid md:grid-cols-2 gap-3">
                  <ViewerFrame scan={primary} label="Current" heightClass="h-[420px]" />
                  <ViewerFrame scan={secondary} label="Comparison" heightClass="h-[420px]" />
                  <div className="md:col-span-2">
                    <OhifCompareLink primary={primary} secondary={secondary} />
                  </div>
                </div>
              ) : (
                <ViewerFrame scan={primary} />
              )
            ) : secondary ? (
              // SB3: two studies side by side, each with its own zoom, pan, window and slice.
              <div className="grid xl:grid-cols-2 gap-3">
                {[
                  { scan: primary, label: 'Current' },
                  { scan: secondary, label: 'Comparison' },
                ].map(({ scan, label }) => (
                  <div
                    key={scan.scan_id}
                    className="bg-slate-950 rounded-xl border border-slate-800 p-3 space-y-2"
                  >
                    <p className="text-[11px] font-mono text-cyan-300">
                      {label} — {studyLabel(scan)}
                    </p>
                    <ImageLab scan={scan} canAnnotate={isClinical} compact />
                  </div>
                ))}
              </div>
            ) : (
              <div className="bg-slate-950 rounded-xl border border-slate-800 p-3">
                <ImageLab key={primary.scan_id} scan={primary} canAnnotate={isClinical} />
              </div>
            )}
            <CdssResultPanel scanId={primary.scan_id} canReview={isClinical} />
          </div>
        </div>
      ) : null}
    </div>
  );
};
