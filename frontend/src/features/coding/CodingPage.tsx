import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Tags } from 'lucide-react';
import { recordApi } from '../../api/endpoints';
import { useAuthStore } from '../../store/authStore';
import { DiagnosisCoder } from '../record/DiagnosesTab';
import {
  Badge,
  Card,
  Empty,
  ErrorNote,
  buttonClass,
  ghostButtonClass,
  inputClass,
} from '../record/ui';

/** A small, valid release a first-time admin can load to see the import work. */
const EXAMPLE_RELEASE = {
  name: 'Example shoulder release',
  version: '2027-01-example',
  fictional: true,
  notes: 'Example only: shows the file format. Importing it twice changes nothing.',
  codes: [
    { code: 'S43.0', description: 'Dislocation of shoulder joint' },
    { code: 'M75.1', description: 'Rotator cuff syndrome' },
  ],
  concepts: [
    { concept_id: 'EX-SHOULDER-DISLOC', term: 'Dislocation of shoulder', semantic_tag: 'disorder' },
    { concept_id: 'EX-RCUFF-TEAR', term: 'Rotator cuff tear', semantic_tag: 'disorder' },
  ],
  rules: [
    {
      concept: 'EX-SHOULDER-DISLOC',
      group: 1,
      priority: 1,
      rule: 'TRUE',
      advice: 'ALWAYS S43.0',
      target: 'S43.0',
    },
    {
      concept: 'EX-RCUFF-TEAR',
      group: 1,
      priority: 1,
      rule: 'TRUE',
      advice: 'ALWAYS M75.1',
      target: 'M75.1',
    },
  ],
};

/** Coding review list (SB1.9), terminology releases (SB1.12), duplicates (2.31), export (3.4). */
export const CodingPage: React.FC = () => {
  const qc = useQueryClient();
  const user = useAuthStore((s) => s.user);
  const isAdmin = user?.role === 'admin';
  const canConfirm = user?.staff_type === 'doctor' || user?.staff_type === 'radiologist';

  const pending = useQuery({
    queryKey: ['diagnoses', 'pending'],
    queryFn: async () => (await recordApi.pendingDiagnoses()).data,
  });
  const releases = useQuery({
    queryKey: ['releases'],
    queryFn: async () => (await recordApi.releases()).data,
  });
  const duplicates = useQuery({
    queryKey: ['duplicates'],
    queryFn: async () => (await recordApi.duplicates()).data,
  });

  const [releaseJson, setReleaseJson] = useState('');
  const importRelease = useMutation({
    mutationFn: async () => {
      let parsed: unknown;
      try {
        parsed = JSON.parse(releaseJson);
      } catch {
        throw new Error('The release file is not valid JSON.');
      }
      return recordApi.importRelease(parsed);
    },
    onSuccess: () => {
      setReleaseJson('');
      qc.invalidateQueries({ queryKey: ['releases'] });
    },
  });
  const activate = useMutation({
    mutationFn: (id: number) => recordApi.activateRelease(id),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['releases'] }),
  });
  const exportCsv = useMutation({
    mutationFn: async () => {
      const blob = (await recordApi.exportCsv()).data;
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = 'hcis-deidentified.csv';
      a.click();
      URL.revokeObjectURL(url);
    },
  });

  return (
    <div className="space-y-5">
      <header className="flex items-center gap-2">
        <Tags className="w-6 h-6 text-blue-600" />
        <div>
          <h1 className="text-xl font-bold text-slate-900">Coding & Data Quality</h1>
          <p className="text-xs text-slate-500">
            SNOMED CT diagnoses map to ICD-10 by rule; a clinician confirms before a code is
            assigned. Linked charges stay on hold until then.
          </p>
        </div>
      </header>

      <Card
        title="Pending coding review"
        action={<Badge tone="amber">{(pending.data ?? []).length} open</Badge>}
      >
        <ErrorNote error={pending.error} />
        {(pending.data ?? []).length === 0 && <Empty>Nothing awaits coding.</Empty>}
        <div className="space-y-2">
          {(pending.data ?? []).map((d) => (
            <DiagnosisCoder key={d.diagnosis_id} diagnosis={d} canConfirm={canConfirm} />
          ))}
        </div>
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Terminology releases">
          <ul className="divide-y divide-slate-100 text-sm">
            {(releases.data ?? []).map((r) => (
              <li key={r.release_id} className="flex items-center justify-between gap-2 py-1.5">
                <span>
                  {r.name} {r.version}{' '}
                  <Badge tone={r.status === 'active' ? 'green' : 'slate'}>{r.status}</Badge>{' '}
                  {r.fictional && <Badge tone="amber">fictional</Badge>}
                </span>
                {isAdmin && r.status !== 'active' && (
                  <button
                    type="button"
                    className={ghostButtonClass}
                    onClick={() => activate.mutate(r.release_id)}
                  >
                    Activate
                  </button>
                )}
              </li>
            ))}
          </ul>
          {isAdmin && (
            <form
              className="space-y-2"
              onSubmit={(e) => {
                e.preventDefault();
                importRelease.mutate();
              }}
            >
              <textarea
                className={`${inputClass} font-mono text-xs`}
                rows={4}
                aria-label="Release JSON"
                placeholder='{"name": "...", "version": "...", "concepts": [...], "rules": [...]}'
                value={releaseJson}
                onChange={(e) => setReleaseJson(e.target.value)}
              />
              <p className="text-[11px] text-slate-500">
                A release is a JSON file that says which ICD-10 code each diagnosis gets. Paste one,
                or load the example to see the format.
              </p>
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  className={ghostButtonClass}
                  onClick={() => setReleaseJson(JSON.stringify(EXAMPLE_RELEASE, null, 2))}
                >
                  Load example
                </button>
                <button
                  className={buttonClass}
                  disabled={!releaseJson.trim() || importRelease.isPending}
                >
                  Validate & import as draft
                </button>
              </div>
            </form>
          )}
          <ErrorNote error={importRelease.error || activate.error} />
        </Card>

        <Card title="Possible duplicate patients">
          <ErrorNote error={duplicates.error} />
          {(duplicates.data ?? []).length === 0 && <Empty>No likely duplicates found.</Empty>}
          <ul className="space-y-2 text-sm">
            {(duplicates.data ?? []).map((pair, i) => (
              <li key={i} className="rounded-lg border border-slate-200 p-2">
                <p className="font-medium">
                  {pair.patients.map((p) => `${p.full_name} (${p.mrn})`).join(' ↔ ')}
                </p>
                <p className="text-[11px] text-slate-500">
                  Score {pair.score}: {pair.reasons.join(', ')}. Review before any merge.
                </p>
              </li>
            ))}
          </ul>
          {isAdmin && (
            <div className="border-t border-slate-100 pt-2">
              <button
                type="button"
                className={ghostButtonClass}
                disabled={exportCsv.isPending}
                onClick={() => exportCsv.mutate()}
              >
                Download de-identified research export (consenting patients only)
              </button>
              <ErrorNote error={exportCsv.error} />
            </div>
          )}
        </Card>
      </div>
    </div>
  );
};
