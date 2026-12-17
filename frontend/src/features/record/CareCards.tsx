import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertTriangle, Bell, Info } from 'lucide-react';
import { recordApi } from '../../api/endpoints';
import { Badge, Card, Empty, ErrorNote, buttonClass, ghostButtonClass, inputClass } from './ui';

const LEVEL = {
  alert: { icon: AlertTriangle, cls: 'border-rose-200 bg-rose-50 text-rose-800' },
  warning: { icon: Bell, cls: 'border-amber-200 bg-amber-50 text-amber-800' },
  info: { icon: Info, cls: 'border-sky-200 bg-sky-50 text-sky-800' },
} as const;

/** Clinical reminders (3.10), computed by rules on the server. */
export const RemindersCard: React.FC<{ patientId: number }> = ({ patientId }) => {
  const reminders = useQuery({
    queryKey: ['record', patientId, 'reminders'],
    queryFn: async () => (await recordApi.reminders(patientId)).data,
  });
  const items = reminders.data ?? [];
  if (reminders.isLoading) return null;
  return (
    <section aria-label="Reminders" className="space-y-1.5">
      <ErrorNote error={reminders.error} />
      {items.length === 0 && !reminders.error && (
        <Empty>No reminders: the record is up to date.</Empty>
      )}
      {items.map((r, i) => {
        const { icon: Icon, cls } = LEVEL[r.level];
        return (
          <p
            key={`${r.kind}-${i}`}
            className={`flex items-start gap-2 rounded-lg border px-3 py-2 text-xs ${cls}`}
          >
            <Icon className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            {r.message}
          </p>
        );
      })}
    </section>
  );
};

/** Insurance payer and coverage (2.14, 4.4). */
export const CoverageCard: React.FC<{ patientId: number; canEdit: boolean }> = ({
  patientId,
  canEdit,
}) => {
  const qc = useQueryClient();
  const coverages = useQuery({
    queryKey: ['record', patientId, 'coverages'],
    queryFn: async () => (await recordApi.coverages(patientId)).data,
  });
  const empty = {
    payer_name: '',
    member_id: '',
    plan_name: '',
    coverage_percent: '80',
    valid_from: '',
  };
  const [form, setForm] = useState(empty);
  const add = useMutation({
    mutationFn: () =>
      recordApi.addCoverage(patientId, {
        ...form,
        coverage_percent: Number(form.coverage_percent),
        valid_from: form.valid_from || undefined,
        plan_name: form.plan_name || null,
      }),
    onSuccess: () => {
      setForm(empty);
      qc.invalidateQueries({ queryKey: ['record', patientId, 'coverages'] });
    },
  });
  const toggle = useMutation({
    mutationFn: (args: { id: number; active: boolean }) =>
      recordApi.setCoverageActive(args.id, args.active),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['record', patientId, 'coverages'] }),
  });

  return (
    <Card title="Insurance">
      {(coverages.data ?? []).length === 0 && <Empty>Self-pay: no insurance on file.</Empty>}
      <ul className="divide-y divide-slate-100 text-sm">
        {(coverages.data ?? []).map((c) => (
          <li key={c.coverage_id} className="flex items-center justify-between gap-2 py-1.5">
            <span>
              {c.payer_name} {c.plan_name && `(${c.plan_name})`}{' '}
              <span className="text-xs text-slate-500">member {c.member_id}</span>{' '}
              <Badge tone="blue">{c.coverage_percent}% covered</Badge>{' '}
              {!c.active && <Badge>inactive</Badge>}
            </span>
            {canEdit && (
              <button
                type="button"
                className={ghostButtonClass}
                onClick={() => toggle.mutate({ id: c.coverage_id, active: !c.active })}
              >
                {c.active ? 'Deactivate' : 'Reactivate'}
              </button>
            )}
          </li>
        ))}
      </ul>
      {canEdit && (
        <form
          className="grid gap-2 sm:grid-cols-2"
          onSubmit={(e) => {
            e.preventDefault();
            add.mutate();
          }}
        >
          <input
            className={inputClass}
            aria-label="Payer"
            placeholder="Payer (insurance company)"
            required
            maxLength={120}
            value={form.payer_name}
            onChange={(e) => setForm({ ...form, payer_name: e.target.value })}
          />
          <input
            className={inputClass}
            aria-label="Member ID"
            placeholder="Member ID"
            required
            maxLength={40}
            value={form.member_id}
            onChange={(e) => setForm({ ...form, member_id: e.target.value })}
          />
          <input
            className={inputClass}
            aria-label="Plan"
            placeholder="Plan (optional)"
            maxLength={80}
            value={form.plan_name}
            onChange={(e) => setForm({ ...form, plan_name: e.target.value })}
          />
          <input
            className={inputClass}
            type="number"
            aria-label="Coverage percent"
            min={0}
            max={100}
            required
            value={form.coverage_percent}
            onChange={(e) => setForm({ ...form, coverage_percent: e.target.value })}
          />
          <input
            className={inputClass}
            type="date"
            aria-label="Valid from"
            value={form.valid_from}
            onChange={(e) => setForm({ ...form, valid_from: e.target.value })}
          />
          <button className={buttonClass} disabled={add.isPending}>
            Add policy
          </button>
        </form>
      )}
      <ErrorNote error={add.error || toggle.error} />
    </Card>
  );
};

/** External record import (2.18): a FHIR Bundle from another system, source preserved. */
export const BundleImportCard: React.FC<{ patientId: number }> = ({ patientId }) => {
  const qc = useQueryClient();
  const [text, setText] = useState('');
  const run = useMutation({
    mutationFn: async () => {
      let bundle: unknown;
      try {
        bundle = JSON.parse(text);
      } catch {
        throw new Error('This is not valid JSON.');
      }
      return (await recordApi.importBundle(patientId, bundle)).data;
    },
    onSuccess: () => {
      setText('');
      qc.invalidateQueries({ queryKey: ['record', patientId] });
    },
  });
  return (
    <Card title="Import from another system (FHIR Bundle)">
      <textarea
        className={`${inputClass} font-mono text-xs`}
        rows={4}
        aria-label="FHIR Bundle JSON"
        placeholder='{"resourceType": "Bundle", "type": "collection", "entry": [...]}'
        value={text}
        onChange={(e) => setText(e.target.value)}
      />
      <button
        type="button"
        className={buttonClass}
        disabled={!text.trim() || run.isPending}
        onClick={() => run.mutate()}
      >
        Import allergies, conditions and observations
      </button>
      {run.data && (
        <p className="text-xs text-emerald-700">
          Imported {run.data.imported.AllergyIntolerance} allergies, {run.data.imported.Condition}{' '}
          conditions and {run.data.imported.Observation} observations from {run.data.source}.
          {run.data.skipped.length > 0 && ` Skipped: ${run.data.skipped.join('; ')}.`}
        </p>
      )}
      <ErrorNote error={run.error} />
    </Card>
  );
};
