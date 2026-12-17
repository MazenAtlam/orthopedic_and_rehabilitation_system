import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ShieldAlert } from 'lucide-react';
import { recordApi } from '../../api/endpoints';
import type { ConsentScope, Problem, Severity } from '../../types/clinical';
import {
  Badge,
  Card,
  Empty,
  ErrorNote,
  TrendChart,
  buttonClass,
  ghostButtonClass,
  inputClass,
} from './ui';
import { BundleImportCard, CoverageCard, RemindersCard } from './CareCards';

const CONSENTS: { scope: ConsentScope; label: string; help: string }[] = [
  {
    scope: 'data_sharing',
    label: 'Share my record with other providers',
    help: 'FHIR/HL7 exchange with referring hospitals.',
  },
  {
    scope: 'research',
    label: 'Use my de-identified data for research',
    help: 'Only coded data, without name, IDs or exact dates.',
  },
  {
    scope: 'portal_results',
    label: 'Show results in the patient portal',
    help: 'Final reports and lab results only.',
  },
];

interface Props {
  patientId: number;
  isStaff: boolean;
}

/** Summary card (8.4), allergies (2.22), problem list (2.20), consent (8.3) and trends (3.11). */
export const SummaryTab: React.FC<Props> = ({ patientId, isStaff }) => {
  const qc = useQueryClient();
  const refresh = () => qc.invalidateQueries({ queryKey: ['record', patientId] });
  const summary = useQuery({
    queryKey: ['record', patientId, 'summary'],
    queryFn: async () => (await recordApi.summary(patientId)).data,
  });
  const problems = useQuery({
    queryKey: ['record', patientId, 'problems'],
    queryFn: async () => (await recordApi.problems(patientId)).data,
  });
  const allergies = useQuery({
    queryKey: ['record', patientId, 'allergies'],
    queryFn: async () => (await recordApi.allergies(patientId)).data,
  });
  const measures = useQuery({
    queryKey: ['record', patientId, 'observations'],
    queryFn: async () => (await recordApi.observations(patientId)).data,
  });

  const [allergy, setAllergy] = useState({ substance: '', reaction: '', severity: 'moderate' });
  const addAllergy = useMutation({
    mutationFn: () => recordApi.addAllergy(patientId, allergy),
    onSuccess: () => {
      setAllergy({ substance: '', reaction: '', severity: 'moderate' });
      refresh();
    },
  });
  const allergyStatus = useMutation({
    mutationFn: (args: { id: number; status: 'active' | 'inactive' }) =>
      recordApi.setAllergyStatus(args.id, args.status),
    onSuccess: refresh,
  });

  const [problem, setProblem] = useState({ description: '', icd10_code: '', onset_date: '' });
  const addProblem = useMutation({
    mutationFn: () =>
      recordApi.addProblem(patientId, {
        description: problem.description,
        icd10_code: problem.icd10_code || null,
        onset_date: problem.onset_date || null,
      }),
    onSuccess: () => {
      setProblem({ description: '', icd10_code: '', onset_date: '' });
      refresh();
    },
  });
  const problemStatus = useMutation({
    mutationFn: (args: { id: number; status: Problem['status'] }) =>
      recordApi.setProblemStatus(args.id, args.status),
    onSuccess: refresh,
  });

  const consent = useMutation({
    mutationFn: (args: { scope: ConsentScope; granted: boolean }) =>
      recordApi.setConsent(patientId, args.scope, args.granted),
    onSuccess: refresh,
  });

  const [measure, setMeasure] = useState({ code: '72514-3', value: '' });
  const addMeasure = useMutation({
    mutationFn: () => recordApi.addMeasure(patientId, measure.code, Number(measure.value)),
    onSuccess: () => {
      setMeasure((m) => ({ ...m, value: '' }));
      refresh();
    },
  });

  const s = summary.data;
  const series = (code: string) =>
    (measures.data ?? [])
      .filter((o) => o.loinc_code === code && o.value_numeric != null)
      .map((o) => ({ at: o.observed_at, value: o.value_numeric as number }));
  const activeAllergies = (allergies.data ?? []).filter((a) => a.status === 'active');

  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <div className="lg:col-span-2">
        <RemindersCard patientId={patientId} />
      </div>
      <Card title="Patient summary">
        <ErrorNote error={summary.error} fallback="Could not load the summary." />
        {s && (
          <div className="space-y-2 text-sm">
            <p>
              <span className="font-semibold">{s.full_name}</span>{' '}
              <span className="text-slate-500">MRN {s.mrn ?? '—'}</span>
            </p>
            {activeAllergies.length > 0 ? (
              <p className="flex flex-wrap items-center gap-1.5 text-rose-700">
                <ShieldAlert className="w-4 h-4" />
                <span className="font-semibold">Allergies:</span>
                {activeAllergies.map((a) => (
                  <Badge key={a.allergy_id} tone={a.severity === 'severe' ? 'red' : 'amber'}>
                    {a.substance}
                  </Badge>
                ))}
              </p>
            ) : (
              <p className="text-slate-500">No known allergies recorded.</p>
            )}
            <p>
              <span className="font-semibold">Active problems:</span>{' '}
              {s.active_problems.map((p) => p.description).join(', ') || 'none'}
            </p>
            <p>
              <span className="font-semibold">Current encounter:</span>{' '}
              {s.current_encounter
                ? `${s.current_encounter.encounter_class} at ${s.current_encounter.location ?? '—'}`
                : 'none'}
            </p>
            <p>
              <span className="font-semibold">Open orders:</span>{' '}
              {s.open_orders.map((o) => `${o.display} (${o.status})`).join(', ') || 'none'}
            </p>
            {isStaff && s.pending_coding > 0 && (
              <Badge tone="amber">{s.pending_coding} diagnosis awaiting coding</Badge>
            )}
          </div>
        )}
      </Card>

      <Card title="Allergies">
        {(allergies.data ?? []).length === 0 && <Empty>No allergies recorded.</Empty>}
        <ul className="divide-y divide-slate-100 text-sm">
          {(allergies.data ?? []).map((a) => (
            <li key={a.allergy_id} className="flex items-center justify-between gap-2 py-1.5">
              <span className={a.status === 'inactive' ? 'line-through text-slate-400' : ''}>
                {a.substance}
                {a.reaction ? ` — ${a.reaction}` : ''}{' '}
                <Badge tone={a.severity === 'severe' ? 'red' : 'amber'}>{a.severity}</Badge>{' '}
                {a.patient_reported && <Badge tone="blue">patient-reported</Badge>}
              </span>
              {isStaff && (
                <button
                  type="button"
                  className={ghostButtonClass}
                  onClick={() =>
                    allergyStatus.mutate({
                      id: a.allergy_id,
                      status: a.status === 'active' ? 'inactive' : 'active',
                    })
                  }
                >
                  {a.status === 'active' ? 'Mark inactive' : 'Reactivate'}
                </button>
              )}
            </li>
          ))}
        </ul>
        <form
          className="grid gap-2 sm:grid-cols-[1fr_1fr_auto_auto]"
          onSubmit={(e) => {
            e.preventDefault();
            addAllergy.mutate();
          }}
        >
          <input
            className={inputClass}
            aria-label="Substance"
            placeholder="Substance (e.g. Penicillin)"
            value={allergy.substance}
            onChange={(e) => setAllergy({ ...allergy, substance: e.target.value })}
            required
            maxLength={150}
          />
          <input
            className={inputClass}
            aria-label="Reaction"
            placeholder="Reaction"
            value={allergy.reaction}
            onChange={(e) => setAllergy({ ...allergy, reaction: e.target.value })}
            maxLength={255}
          />
          <select
            className={inputClass}
            aria-label="Severity"
            value={allergy.severity}
            onChange={(e) => setAllergy({ ...allergy, severity: e.target.value as Severity })}
          >
            <option value="mild">mild</option>
            <option value="moderate">moderate</option>
            <option value="severe">severe</option>
          </select>
          <button className={buttonClass} disabled={addAllergy.isPending}>
            Add allergy
          </button>
        </form>
        <ErrorNote error={addAllergy.error} />
      </Card>

      <Card title="Problem list">
        {(problems.data ?? []).length === 0 && <Empty>No problems recorded.</Empty>}
        <ul className="divide-y divide-slate-100 text-sm">
          {(problems.data ?? []).map((p) => (
            <li key={p.problem_id} className="flex items-center justify-between gap-2 py-1.5">
              <span>
                {p.description} {p.icd10_code && <Badge>{p.icd10_code}</Badge>}{' '}
                <Badge tone={p.status === 'active' ? 'green' : 'slate'}>{p.status}</Badge>
              </span>
              {isStaff && p.status === 'active' && (
                <button
                  type="button"
                  className={ghostButtonClass}
                  onClick={() => problemStatus.mutate({ id: p.problem_id, status: 'resolved' })}
                >
                  Resolve
                </button>
              )}
            </li>
          ))}
        </ul>
        {isStaff && (
          <form
            className="grid gap-2 sm:grid-cols-[2fr_1fr_1fr_auto]"
            onSubmit={(e) => {
              e.preventDefault();
              addProblem.mutate();
            }}
          >
            <input
              className={inputClass}
              aria-label="Problem"
              placeholder="Problem"
              value={problem.description}
              onChange={(e) => setProblem({ ...problem, description: e.target.value })}
              required
              maxLength={255}
            />
            <input
              className={inputClass}
              aria-label="ICD-10 code"
              placeholder="ICD-10 (optional)"
              value={problem.icd10_code}
              onChange={(e) => setProblem({ ...problem, icd10_code: e.target.value.toUpperCase() })}
              maxLength={10}
            />
            <input
              className={inputClass}
              type="date"
              aria-label="Onset date"
              value={problem.onset_date}
              max={new Date().toISOString().slice(0, 10)}
              onChange={(e) => setProblem({ ...problem, onset_date: e.target.value })}
            />
            <button className={buttonClass} disabled={addProblem.isPending}>
              Add
            </button>
          </form>
        )}
        <ErrorNote error={addProblem.error} />
      </Card>

      <Card title="Consent">
        <ul className="space-y-2">
          {CONSENTS.map((c) => {
            const state = s?.consents[c.scope];
            return (
              <li key={c.scope} className="flex items-start justify-between gap-3 text-sm">
                <span>
                  {c.label}
                  <span className="block text-[11px] text-slate-500">{c.help}</span>
                </span>
                <label className="inline-flex items-center gap-1.5 text-xs">
                  <input
                    type="checkbox"
                    checked={Boolean(state?.granted)}
                    disabled={consent.isPending}
                    onChange={(e) => consent.mutate({ scope: c.scope, granted: e.target.checked })}
                  />
                  {state ? (state.granted ? 'Granted' : 'Withdrawn') : 'Not asked'}
                </label>
              </li>
            );
          })}
        </ul>
        <ErrorNote error={consent.error} />
      </Card>

      <Card title="Rehabilitation progress (pain and range of motion)">
        <div className="grid gap-3 sm:grid-cols-2">
          <TrendChart points={series('72514-3')} min={0} max={10} unit="/10" label="Pain score" />
          <TrendChart
            points={series('ROM-KNEE-FLEX')}
            min={0}
            max={150}
            unit="°"
            label="Knee flexion"
          />
        </div>
        <form
          className="flex flex-wrap gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            addMeasure.mutate();
          }}
        >
          <select
            className={`${inputClass} w-auto`}
            aria-label="Measure"
            value={measure.code}
            onChange={(e) => setMeasure({ ...measure, code: e.target.value })}
          >
            <option value="72514-3">Pain (0-10)</option>
            <option value="ROM-KNEE-FLEX">Knee flexion (degrees)</option>
          </select>
          <input
            className={`${inputClass} w-28`}
            type="number"
            aria-label="Value"
            min={0}
            max={measure.code === '72514-3' ? 10 : 150}
            step={measure.code === '72514-3' ? 1 : 1}
            required
            value={measure.value}
            onChange={(e) => setMeasure({ ...measure, value: e.target.value })}
          />
          <button className={buttonClass} disabled={addMeasure.isPending}>
            Record
          </button>
        </form>
        <ErrorNote error={addMeasure.error} />
      </Card>
      <CoverageCard patientId={patientId} canEdit={isStaff} />
      {isStaff && <BundleImportCard patientId={patientId} />}
    </div>
  );
};
