import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { MessageSquarePlus, Ruler } from 'lucide-react';
import { extractApiError } from '../../api/client';
import { imagingApi } from '../../api/endpoints';
import type { ScanAnnotation } from '../../types';
import { formatDateTime } from '../../utils/formatters';

interface AnnotationsPanelProps {
  scanId: number;
  canAnnotate: boolean;
}

type AnnotationType = ScanAnnotation['type'];

const UNITS: Partial<Record<AnnotationType, string>> = { length: 'mm', angle: '°' };

function describeAnnotation(annotation: ScanAnnotation): string {
  if (annotation.type === 'bbox') {
    // C8 / decision D19: AI boxes are shown without a percentage.
    const version = annotation.data?.model_version;
    if (typeof version === 'string' && version.startsWith('ortho-rules-')) {
      return 'Reviewed image region';
    }
    const label = typeof annotation.data?.label === 'string' ? annotation.data.label : '';
    return label ? `AI box accepted: ${label}` : 'AI box accepted';
  }
  const value = annotation.data?.value;
  const unit = typeof annotation.data?.unit === 'string' ? annotation.data.unit : '';
  if (typeof value === 'number' || typeof value === 'string') {
    const shown = typeof value === 'number' ? Number(value.toFixed(1)) : value;
    return `${shown}${unit === '°' ? '' : ' '}${unit}`.trim();
  }
  return '';
}

/**
 * B2: measurements and notes saved on a study (and therefore on the patient
 * record). Staff can add them; patients see them read-only.
 */
export const AnnotationsPanel: React.FC<AnnotationsPanelProps> = ({ scanId, canAnnotate }) => {
  const queryClient = useQueryClient();
  const [type, setType] = useState<AnnotationType>('note');
  const [value, setValue] = useState('');
  const [note, setNote] = useState('');
  const [formError, setFormError] = useState<string | null>(null);

  const annotationsQuery = useQuery({
    queryKey: ['annotations', scanId],
    queryFn: async () => (await imagingApi.listAnnotations(scanId)).data,
  });

  const saveMutation = useMutation({
    mutationFn: (payload: Parameters<typeof imagingApi.saveAnnotation>[1]) =>
      imagingApi.saveAnnotation(scanId, payload),
    onSuccess: () => {
      setValue('');
      setNote('');
      setFormError(null);
      queryClient.invalidateQueries({ queryKey: ['annotations', scanId] });
    },
    onError: (err) => setFormError(extractApiError(err, 'Could not save the annotation.')),
  });

  const needsValue = type === 'length' || type === 'angle';

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);
    const data: Record<string, unknown> = { source: 'web' };
    if (needsValue) {
      const numeric = Number(value);
      if (!value.trim() || !Number.isFinite(numeric) || numeric <= 0) {
        setFormError(`Enter a positive ${type === 'length' ? 'length' : 'angle'}.`);
        return;
      }
      if (type === 'angle' && numeric > 360) {
        setFormError('An angle must be 360° or less.');
        return;
      }
      data.value = numeric;
      data.unit = UNITS[type];
    }
    if (type === 'note' && !note.trim()) {
      setFormError('Enter the note text.');
      return;
    }
    saveMutation.mutate({ type, data, note: note.trim() || null });
  };

  const annotations = annotationsQuery.data ?? [];

  return (
    <div className="bg-white p-4 rounded-xl border border-slate-200 space-y-3">
      <h3 className="text-xs font-bold uppercase tracking-wider text-slate-600 flex items-center gap-1.5">
        <Ruler className="w-4 h-4" />
        Measurements & Notes
      </h3>

      {annotationsQuery.isError && (
        <p role="alert" className="text-xs text-rose-600">
          {extractApiError(annotationsQuery.error, 'Could not load annotations.')}
        </p>
      )}

      {annotationsQuery.isLoading ? (
        <p className="text-xs text-slate-500">Loading annotations...</p>
      ) : annotations.length === 0 ? (
        <p className="text-xs text-slate-500">No measurements or notes on this study.</p>
      ) : (
        <ul className="space-y-2 max-h-56 overflow-y-auto">
          {annotations.map((ann) => (
            <li
              key={ann.annotation_id}
              className="text-xs border border-slate-200 rounded-lg px-2.5 py-2 bg-slate-50"
            >
              <div className="flex justify-between gap-2">
                <span className="font-semibold text-slate-800">
                  <span className="capitalize">{ann.type}</span>
                  {describeAnnotation(ann) && (
                    <span className="ml-1.5 font-mono text-emerald-700">
                      {describeAnnotation(ann)}
                    </span>
                  )}
                </span>
                <span className="text-slate-400 shrink-0 whitespace-nowrap">
                  {formatDateTime(ann.created_at)}
                </span>
              </div>
              {ann.note && <p className="text-slate-600 mt-0.5">{ann.note}</p>}
            </li>
          ))}
        </ul>
      )}

      {canAnnotate && (
        <form onSubmit={handleSubmit} className="space-y-2 border-t border-slate-100 pt-3">
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label
                htmlFor={`ann-type-${scanId}`}
                className="block text-[11px] text-slate-600 mb-0.5"
              >
                Type
              </label>
              <select
                id={`ann-type-${scanId}`}
                value={type}
                onChange={(e) => setType(e.target.value as AnnotationType)}
                className="w-full px-2 py-1.5 border border-slate-300 rounded-lg text-xs bg-white"
              >
                <option value="note">Note</option>
                <option value="length">Length (mm)</option>
                <option value="angle">Angle (°)</option>
                <option value="arrow">Arrow marker</option>
              </select>
            </div>
            {needsValue && (
              <div>
                <label
                  htmlFor={`ann-value-${scanId}`}
                  className="block text-[11px] text-slate-600 mb-0.5"
                >
                  Value ({UNITS[type]})
                </label>
                <input
                  id={`ann-value-${scanId}`}
                  type="number"
                  step="0.1"
                  min="0"
                  value={value}
                  onChange={(e) => setValue(e.target.value)}
                  className="w-full px-2 py-1.5 border border-slate-300 rounded-lg text-xs"
                />
              </div>
            )}
          </div>
          <div>
            <label
              htmlFor={`ann-note-${scanId}`}
              className="block text-[11px] text-slate-600 mb-0.5"
            >
              Note
            </label>
            <input
              id={`ann-note-${scanId}`}
              maxLength={2000}
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder="e.g., Medial joint space narrowing"
              className="w-full px-2 py-1.5 border border-slate-300 rounded-lg text-xs"
            />
          </div>
          {formError && (
            <p role="alert" className="text-xs text-rose-600">
              {formError}
            </p>
          )}
          <button
            type="submit"
            disabled={saveMutation.isPending}
            className="w-full flex items-center justify-center gap-1.5 bg-slate-900 hover:bg-slate-800 disabled:opacity-60 text-white py-2 rounded-lg text-xs font-medium"
          >
            <MessageSquarePlus className="w-3.5 h-3.5" />
            {saveMutation.isPending ? 'Saving...' : 'Save to Patient Record'}
          </button>
        </form>
      )}
    </div>
  );
};
