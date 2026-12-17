import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { FlaskConical } from 'lucide-react';
import { recordApi } from '../../api/endpoints';
import type { Diagnosis } from '../../types/clinical';
import { Badge, Card, Empty, ErrorNote, buttonClass, ghostButtonClass, inputClass } from './ui';

const STATUS_TONE = { pending_coding: 'amber', proposed: 'blue', confirmed: 'green' } as const;
const STATUS_TEXT = {
  pending_coding: 'pending coding',
  proposed: 'proposed',
  confirmed: 'confirmed',
} as const;

/** Clinician review of the SNOMED → ICD-10 suggestion: accept, correct, confirm (SB1.8-SB1.10). */
export const DiagnosisCoder: React.FC<{ diagnosis: Diagnosis; canConfirm: boolean }> = ({
  diagnosis,
  canConfirm,
}) => {
  const qc = useQueryClient();
  const groups = diagnosis.suggestions.length ? diagnosis.suggestions.map((s) => s.group) : [1];
  const initial = Object.fromEntries(
    groups.map((g) => {
      const confirmed = diagnosis.codes.find((c) => c.map_group === g)?.icd10_code;
      const suggested = diagnosis.suggestions.find((s) => s.group === g)?.target;
      return [g, confirmed ?? suggested ?? ''];
    }),
  ) as Record<number, string>;
  const [picks, setPicks] = useState<Record<number, string>>(initial);
  const save = useMutation({
    mutationFn: (confirm: boolean) =>
      recordApi.setCodes(
        diagnosis.diagnosis_id,
        Object.entries(picks)
          .filter(([, code]) => code.trim())
          .map(([group, code]) => ({ group: Number(group), code: code.trim().toUpperCase() })),
        confirm,
      ),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['record', diagnosis.patient_id] });
      qc.invalidateQueries({ queryKey: ['diagnoses'] });
      qc.invalidateQueries({ queryKey: ['invoices'] });
    },
  });
  const confirmed = diagnosis.coding_status === 'confirmed';

  return (
    <div className="rounded-lg border border-slate-200 p-3 text-sm space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-semibold">{diagnosis.term}</span>
        <span className="font-mono text-xs text-slate-500">{diagnosis.snomed_concept}</span>
        <Badge tone={STATUS_TONE[diagnosis.coding_status]}>
          {STATUS_TEXT[diagnosis.coding_status]}
        </Badge>
        {diagnosis.fictional && (
          <Badge tone="amber">
            <FlaskConical className="w-3 h-3 mr-1" />
            fictional test data
          </Badge>
        )}
      </div>
      <p className="text-[11px] text-slate-500">
        {diagnosis.patient_name} · {new Date(diagnosis.recorded_at).toLocaleString()} ·{' '}
        {diagnosis.release}
        {Array.isArray(diagnosis.context) &&
          diagnosis.context.length > 0 &&
          ` · context ${diagnosis.context.join(', ')}`}
      </p>
      {diagnosis.suggestions.length === 0 && !confirmed && (
        <p className="text-xs text-amber-700">
          No map rule matched: choose the ICD-10 code manually.
        </p>
      )}
      <div className="space-y-1.5">
        {groups.map((g) => {
          const s = diagnosis.suggestions.find((x) => x.group === g);
          return (
            <div key={g} className="flex flex-wrap items-center gap-2 text-xs">
              <span className="w-16 text-slate-500">Group {g}</span>
              {confirmed ? (
                <span className="font-mono font-semibold">
                  {diagnosis.codes.find((c) => c.map_group === g)?.icd10_code ?? '—'}
                </span>
              ) : (
                <input
                  className={`${inputClass} w-28 font-mono`}
                  aria-label={`ICD-10 code for group ${g}`}
                  value={picks[g] ?? ''}
                  disabled={!canConfirm}
                  onChange={(e) => setPicks({ ...picks, [g]: e.target.value.toUpperCase() })}
                />
              )}
              {s?.target && <span className="text-slate-500">suggested {s.target}</span>}
              {s?.needs_information && (
                <span className="text-amber-700">
                  needs more information: {s.alternatives.join(' or ')}
                </span>
              )}
              {s?.advice && <span className="text-slate-500 italic">{s.advice}</span>}
            </div>
          );
        })}
        {confirmed &&
          diagnosis.codes.map((c) => (
            <p key={c.map_group} className="text-[11px] text-slate-500">
              {c.icd10_code}: {c.description}
            </p>
          ))}
      </div>
      {canConfirm && !confirmed && (
        <div className="flex gap-2">
          <button
            type="button"
            className={ghostButtonClass}
            disabled={save.isPending}
            onClick={() => save.mutate(false)}
          >
            Save draft
          </button>
          <button
            type="button"
            className={buttonClass}
            disabled={save.isPending}
            onClick={() => save.mutate(true)}
          >
            Confirm coding
          </button>
        </div>
      )}
      <ErrorNote error={save.error} />
    </div>
  );
};

/** Diagnoses for one patient: local SNOMED search, context, and the coder. */
export const DiagnosesTab: React.FC<{
  patientId: number;
  isStaff: boolean;
  canConfirm: boolean;
}> = ({ patientId, isStaff, canConfirm }) => {
  const qc = useQueryClient();
  const diagnoses = useQuery({
    queryKey: ['record', patientId, 'diagnoses'],
    queryFn: async () => (await recordApi.diagnoses(patientId)).data,
  });
  const [query, setQuery] = useState('');
  const [concept, setConcept] = useState('');
  const [context, setContext] = useState('');
  const search = useQuery({
    queryKey: ['snomed', query],
    queryFn: async () => (await recordApi.searchConcepts(query)).data,
    enabled: isStaff && query.trim().length >= 2,
  });
  const add = useMutation({
    mutationFn: () =>
      recordApi.addDiagnosis(patientId, {
        concept_id: concept,
        context: context
          .split(',')
          .map((c) => c.trim())
          .filter(Boolean),
      }),
    onSuccess: () => {
      setConcept('');
      setContext('');
      setQuery('');
      qc.invalidateQueries({ queryKey: ['record', patientId] });
    },
  });

  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_2fr]">
      {isStaff && (
        <Card title="Record a diagnosis (SNOMED CT)">
          <input
            className={inputClass}
            aria-label="Search concepts"
            placeholder="Search the local terminology (e.g. DEMO)"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
          {search.data?.release.fictional && (
            <p className="text-[11px] text-amber-700">
              Release {search.data.release.name} {search.data.release.version} is fictional test
              data, not licensed SNOMED CT.
            </p>
          )}
          <ul className="max-h-48 overflow-y-auto divide-y divide-slate-100">
            {(search.data?.items ?? []).map((c) => (
              <li key={c.concept_id}>
                <button
                  type="button"
                  className={`w-full py-1.5 text-left text-xs hover:bg-slate-50 ${
                    concept === c.concept_id ? 'bg-blue-50' : ''
                  }`}
                  onClick={() => setConcept(c.concept_id)}
                >
                  <span className="font-mono">{c.concept_id}</span> {c.term}
                  {c.semantic_tag && <span className="text-slate-500"> ({c.semantic_tag})</span>}
                </button>
              </li>
            ))}
          </ul>
          <input
            className={inputClass}
            aria-label="Context concepts"
            placeholder="Context concepts, comma-separated (e.g. DEMO-X1)"
            value={context}
            onChange={(e) => setContext(e.target.value)}
          />
          <button
            type="button"
            className={buttonClass}
            disabled={!concept || add.isPending}
            onClick={() => add.mutate()}
          >
            Add diagnosis {concept && `(${concept})`}
          </button>
          <ErrorNote error={add.error || search.error} />
        </Card>
      )}
      <Card title="Diagnoses and ICD-10 coding">
        {(diagnoses.data ?? []).length === 0 && <Empty>No coded diagnoses yet.</Empty>}
        <div className="space-y-2">
          {(diagnoses.data ?? []).map((d) => (
            <DiagnosisCoder key={d.diagnosis_id} diagnosis={d} canConfirm={canConfirm} />
          ))}
        </div>
      </Card>
    </div>
  );
};
