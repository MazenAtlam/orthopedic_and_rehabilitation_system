import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { AlertCircle, Columns2, Plus, Scan as ScanIcon } from 'lucide-react';
import { extractApiError } from '../../api/client';
import { imagingApi } from '../../api/endpoints';
import { usePermissions } from '../../hooks/usePermissions';
import type { Scan } from '../../types';
import { formatDate } from '../../utils/formatters';
import { AnnotationsPanel } from './AnnotationsPanel';
import { CdssResultPanel } from './CdssResultPanel';
import { ScanUploadForm } from './ScanUploadForm';
import { ViewerFrame } from './ViewerFrame';

interface PatientImagingPanelProps {
  patientId: number;
  title?: string;
}

const studyLabel = (scan: Scan) =>
  `${scan.modality ?? 'Study'} • ${scan.body_part ?? 'Unspecified'} • ${
    scan.study_date ? formatDate(scan.study_date) : formatDate(scan.uploaded_at)
  }`;

/**
 * F21 viewer inside the patient profile (staff: any patient, patient: own),
 * with the F24 CDSS panel, B2 measurements/notes and B3 side-by-side comparison.
 */
export const PatientImagingPanel: React.FC<PatientImagingPanelProps> = ({
  patientId,
  title = 'Imaging & AI Decision Support',
}) => {
  const { isClinical } = usePermissions();
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [compareId, setCompareId] = useState<number | null>(null);
  const [compareMode, setCompareMode] = useState(false);
  const [showUpload, setShowUpload] = useState(false);

  const scansQuery = useQuery({
    queryKey: ['scans', patientId],
    queryFn: async () => (await imagingApi.listScans(patientId)).data,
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
        <div className="grid lg:grid-cols-4 gap-4">
          <aside className="space-y-2" aria-label="Imaging studies">
            <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
              Studies ({scans.length})
            </p>
            <ul className="space-y-1.5">
              {scans.map((scan) => {
                const isPrimary = scan.scan_id === primary.scan_id;
                const isSecondary = scan.scan_id === secondary?.scan_id;
                return (
                  <li key={scan.scan_id}>
                    <button
                      type="button"
                      aria-current={isPrimary ? 'true' : undefined}
                      onClick={() => {
                        if (compareMode && !isPrimary) setCompareId(scan.scan_id);
                        else setSelectedId(scan.scan_id);
                      }}
                      className={`w-full text-left px-3 py-2 rounded-lg border text-xs transition ${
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

          <div className="lg:col-span-2 space-y-3">
            {secondary ? (
              <div className="grid md:grid-cols-2 gap-3">
                <ViewerFrame scan={primary} label="Current" heightClass="h-[380px]" />
                <ViewerFrame scan={secondary} label="Comparison" heightClass="h-[380px]" />
              </div>
            ) : (
              <ViewerFrame scan={primary} />
            )}
          </div>

          <div className="space-y-4">
            <CdssResultPanel scanId={primary.scan_id} canReview={isClinical} />
            <AnnotationsPanel scanId={primary.scan_id} canAnnotate={isClinical} />
          </div>
        </div>
      ) : null}
    </div>
  );
};
