import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { AxiosError } from 'axios';
import { History, Pencil } from 'lucide-react';
import { clinicalApi } from '../../api/endpoints';
import type { MedicalRecord } from '../../types';
import { ErrorNote, buttonClass, ghostButtonClass, inputClass } from '../record/ui';

const LABELS: Record<string, string> = {
  visit_date: 'Visit date',
  chief_complaint: 'Chief complaint',
  affected_area: 'Affected area',
  diagnosis: 'Diagnosis',
  icd10_code: 'ICD-10',
  notes: 'Notes',
};

function isConflict(error: unknown): boolean {
  return error instanceof AxiosError && error.response?.status === 409;
}

/** Edit with lost-update protection (B3.3) and version history with restore (B3.2). */
export const RecordEditor: React.FC<{ record: MedicalRecord; canEdit: boolean }> = ({
  record,
  canEdit,
}) => {
  const qc = useQueryClient();
  const [mode, setMode] = useState<'none' | 'edit' | 'history'>('none');
  const [draft, setDraft] = useState({ diagnosis: '', notes: '' });
  const [baseVersion, setBaseVersion] = useState(record.version ?? 1);
  const refresh = () => qc.invalidateQueries({ queryKey: ['records'] });

  const save = useMutation({
    mutationFn: () =>
      clinicalApi.updateRecord(record.record_id, { ...draft, version: baseVersion }),
    onSuccess: () => {
      setMode('none');
      refresh();
      qc.invalidateQueries({ queryKey: ['record-versions', record.record_id] });
    },
  });
  const history = useQuery({
    queryKey: ['record-versions', record.record_id],
    queryFn: async () => (await clinicalApi.recordVersions(record.record_id)).data,
    enabled: mode === 'history',
  });
  const restore = useMutation({
    mutationFn: (version: number) =>
      clinicalApi.restoreRecordVersion(record.record_id, version, record.version ?? 1),
    onSuccess: () => {
      refresh();
      qc.invalidateQueries({ queryKey: ['record-versions', record.record_id] });
    },
  });

  return (
    <div className="pt-1 space-y-2">
      <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-500">
        <span>Version {record.version ?? 1}</span>
        {canEdit && (
          <button
            type="button"
            className={ghostButtonClass}
            onClick={() => {
              setDraft({ diagnosis: record.diagnosis ?? '', notes: record.notes ?? '' });
              setBaseVersion(record.version ?? 1);
              save.reset();
              setMode(mode === 'edit' ? 'none' : 'edit');
            }}
          >
            <Pencil className="w-3 h-3" /> Edit
          </button>
        )}
        <button
          type="button"
          className={ghostButtonClass}
          onClick={() => setMode(mode === 'history' ? 'none' : 'history')}
        >
          <History className="w-3 h-3" /> History
        </button>
      </div>

      {mode === 'edit' && (
        <form
          className="space-y-2"
          onSubmit={(e) => {
            e.preventDefault();
            save.mutate();
          }}
        >
          <input
            className={inputClass}
            aria-label="Diagnosis"
            value={draft.diagnosis}
            maxLength={2000}
            onChange={(e) => setDraft({ ...draft, diagnosis: e.target.value })}
          />
          <textarea
            className={inputClass}
            aria-label="Notes"
            rows={2}
            value={draft.notes}
            maxLength={5000}
            onChange={(e) => setDraft({ ...draft, notes: e.target.value })}
          />
          <button className={buttonClass} disabled={save.isPending}>
            Save (based on version {baseVersion})
          </button>
          {isConflict(save.error) ? (
            <div
              role="alert"
              className="rounded-lg border border-amber-200 bg-amber-50 p-2 text-xs text-amber-800"
            >
              Someone else saved this visit while you were editing. Your text is kept below; reload
              the latest version, then save again.
              <button
                type="button"
                className={`${ghostButtonClass} ml-2`}
                onClick={async () => {
                  await refresh();
                  const latest = (await clinicalApi.getRecord(record.record_id)).data;
                  setBaseVersion(latest.version ?? baseVersion);
                  save.reset();
                }}
              >
                Load latest version
              </button>
            </div>
          ) : (
            <ErrorNote error={save.error} />
          )}
        </form>
      )}

      {mode === 'history' && (
        <div className="space-y-2">
          <ErrorNote error={history.error || restore.error} />
          {history.data?.versions.length === 0 && (
            <p className="text-xs text-slate-500">No earlier versions.</p>
          )}
          <ol className="space-y-2">
            {(history.data?.versions ?? []).map((v) => (
              <li key={v.version} className="rounded border border-slate-200 bg-white p-2 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold">
                    Version {v.version}{' '}
                    <span className="font-normal text-slate-500">
                      ({v.change_kind === 'restore' ? 'before a restore' : 'before an edit'},{' '}
                      {new Date(v.changed_at).toLocaleString()})
                    </span>
                  </span>
                  {canEdit && (
                    <button
                      type="button"
                      className={ghostButtonClass}
                      disabled={restore.isPending}
                      onClick={() => restore.mutate(v.version)}
                    >
                      Restore
                    </button>
                  )}
                </div>
                <ul className="mt-1 space-y-0.5">
                  {v.changes.map((c) => (
                    <li key={c.field}>
                      <span className="text-slate-500">{LABELS[c.field] ?? c.field}:</span>{' '}
                      <del className="text-rose-700">{c.before ?? '—'}</del> →{' '}
                      <ins className="text-emerald-700 no-underline">{c.after ?? '—'}</ins>
                    </li>
                  ))}
                </ul>
              </li>
            ))}
          </ol>
        </div>
      )}
    </div>
  );
};
