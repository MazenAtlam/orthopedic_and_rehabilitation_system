import { Inventory } from './Inventory';
import React, { useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { Gauge } from 'lucide-react';
import { operationsApi } from '../../api/endpoints';
import { useAuthStore } from '../../store/authStore';
import type { SimulationInputs } from '../../types/operations';
import {
  Badge,
  Card,
  Empty,
  ErrorNote,
  TrendChart,
  buttonClass,
  ghostButtonClass,
  inputClass,
} from '../record/ui';

const PRIORITY_TONE = { stat: 'red', urgent: 'amber', routine: 'slate' } as const;
const pct = (v: number | null | undefined) => (v == null ? '—' : `${(v * 100).toFixed(1)}%`);

/** Smart waiting list (B4.1): ranked, with the reasons behind each score. */
const WaitingList: React.FC = () => {
  const list = useQuery({
    queryKey: ['waiting-list'],
    queryFn: async () => (await operationsApi.waitingList()).data,
  });
  return (
    <Card title={`Smart waiting list (${list.data?.length ?? 0})`}>
      <p className="text-xs text-slate-500">
        Unscheduled orders ranked by priority, time waited, latest pain score and age. Each score
        shows its reasons.
      </p>
      <ErrorNote error={list.error} />
      {list.data?.length === 0 && <Empty>No unscheduled orders.</Empty>}
      <ol className="space-y-2">
        {list.data?.slice(0, 15).map((item) => (
          <li key={item.order_id} className="rounded-lg border border-slate-200 p-3 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-bold text-slate-900">#{item.rank}</span>
              <span className="font-medium">{item.patient_name}</span>
              <span className="text-xs text-slate-500">{item.mrn}</span>
              <Badge tone={PRIORITY_TONE[item.priority]}>{item.priority}</Badge>
              {item.overdue && <Badge tone="red">over target ({item.target_days} d)</Badge>}
              <span className="ml-auto font-semibold text-blue-700">score {item.score}</span>
            </div>
            <p className="text-xs text-slate-600">
              {item.category}: {item.display}
            </p>
            <p className="text-xs text-slate-500">{item.reasons.join(' · ')}</p>
          </li>
        ))}
      </ol>
    </Card>
  );
};

const FIELDS: { key: keyof SimulationInputs; label: string; step: number }[] = [
  { key: 'rooms', label: 'Rooms / devices', step: 1 },
  { key: 'slot_minutes', label: 'Slot length (min)', step: 5 },
  { key: 'hours_per_day', label: 'Hours per day', step: 1 },
  { key: 'daily_demand', label: 'New requests per day', step: 1 },
  { key: 'backlog', label: 'Current backlog', step: 1 },
  { key: 'no_show_rate', label: 'No-show rate (0–0.9)', step: 0.05 },
  { key: 'days', label: 'Days to simulate', step: 1 },
];

/** What-if scheduling simulator (B4.2). */
const WhatIf: React.FC = () => {
  const [inputs, setInputs] = useState<SimulationInputs>({
    rooms: 2,
    slot_minutes: 30,
    hours_per_day: 8,
    daily_demand: 30,
    backlog: 40,
    no_show_rate: 0.1,
    days: 30,
  });
  const run = useMutation({
    mutationFn: async (body: SimulationInputs) => (await operationsApi.simulate(body)).data,
  });
  const r = run.data;
  return (
    <Card title="What-if scheduling simulator">
      <form
        className="grid gap-2 sm:grid-cols-4"
        onSubmit={(e) => {
          e.preventDefault();
          run.mutate(inputs);
        }}
      >
        {FIELDS.map((f) => (
          <label key={f.key} className="text-xs text-slate-600">
            {f.label}
            <input
              className={inputClass}
              type="number"
              step={f.step}
              value={inputs[f.key]}
              onChange={(e) => setInputs({ ...inputs, [f.key]: Number(e.target.value) })}
            />
          </label>
        ))}
        <button type="submit" className={`${buttonClass} self-end`} disabled={run.isPending}>
          Run scenario
        </button>
      </form>
      <ErrorNote error={run.error} />
      {r && (
        <div className="space-y-2 text-sm">
          <div className="flex flex-wrap gap-2">
            <Badge tone={r.stable ? 'green' : 'red'}>
              {r.stable ? 'Stable' : 'Queue keeps growing'}
            </Badge>
            <Badge>capacity {r.capacity_per_day}/day</Badge>
            <Badge>mean wait {r.mean_wait_days ?? '—'} days</Badge>
            <Badge>utilisation {pct(r.mean_utilisation)}</Badge>
            <Badge>
              backlog cleared in{' '}
              {r.days_to_clear_backlog == null ? 'never' : `${r.days_to_clear_backlog} days`}
            </Badge>
            <Badge>final backlog {r.final_backlog}</Badge>
          </div>
          <TrendChart
            label="Queue length"
            unit="patients"
            min={0}
            max={Math.max(...r.timeline.map((t) => t.queue), 1)}
            points={r.timeline.map((t) => ({ at: `Day ${t.day}`, value: t.queue }))}
          />
        </div>
      )}
    </Card>
  );
};

/** Model evaluation dashboard (B2.5). */
const ModelCard: React.FC = () => {
  const report = useQuery({
    queryKey: ['model-evaluation'],
    queryFn: async () => (await operationsApi.modelEvaluation()).data,
  });
  const t = report.data?.test;
  return (
    <Card title={`Historical ML evaluation ${report.data ? `(${report.data.model_version})` : ''}`}>
      <ErrorNote error={report.error} />
      {t && (
        <div className="space-y-3 text-sm">
          <p className="text-xs text-slate-500">
            Archived evaluation of the retired detector. The current CDSS is the PyTorch fuzzy
            model. Held-out test split, {t.n_images} radiographs ({t.n_fractured} fractured,{' '}
            {t.n_normal} normal). Dataset: {report.data?.dataset}.
          </p>
          <div className="grid gap-2 sm:grid-cols-4">
            {[
              [
                'Sensitivity',
                pct(t.image_sensitivity),
                `95% CI ${pct(t.image_sensitivity_wilson95[0])}–${pct(t.image_sensitivity_wilson95[1])}`,
              ],
              [
                'Specificity',
                pct(t.image_specificity),
                `95% CI ${pct(t.image_specificity_wilson95[0])}–${pct(t.image_specificity_wilson95[1])}`,
              ],
              ['Box recall', pct(t.box_recall), `precision ${pct(t.box_precision)}`],
              ['mAP@50', t.map50_ultralytics.toFixed(3), `threshold ${report.data?.threshold}`],
            ].map(([label, value, note]) => (
              <div key={label} className="rounded-lg border border-slate-200 p-3">
                <p className="text-xs text-slate-500">{label}</p>
                <p className="text-lg font-bold text-slate-900">{value}</p>
                <p className="text-[11px] text-slate-500">{note}</p>
              </div>
            ))}
          </div>
          <table className="text-xs">
            <caption className="text-left font-medium text-slate-700">
              Confusion matrix (images)
            </caption>
            <tbody>
              <tr>
                <td className="pr-3">True positive {t.image_confusion.tp}</td>
                <td>False positive {t.image_confusion.fp}</td>
              </tr>
              <tr>
                <td className="pr-3">False negative {t.image_confusion.fn}</td>
                <td>True negative {t.image_confusion.tn}</td>
              </tr>
            </tbody>
          </table>
          <p className="text-xs text-amber-700">
            Tuned for high sensitivity (screening): many false positives, so every finding needs
            clinician review. Decision support only, not a diagnosis.
          </p>
        </div>
      )}
    </Card>
  );
};

/** Storage consistency check, database vs PACS (B3.5). Admin only. */
const StorageCheck: React.FC = () => {
  const check = useMutation({
    mutationFn: async () => (await operationsApi.storageConsistency()).data,
  });
  const r = check.data;
  return (
    <Card
      title="Storage consistency (database vs PACS)"
      action={
        <button type="button" className={ghostButtonClass} onClick={() => check.mutate()}>
          Run check
        </button>
      }
    >
      <ErrorNote error={check.error} fallback="The PACS could not be reached." />
      {r && (
        <div className="space-y-1 text-sm">
          <Badge tone={r.consistent ? 'green' : 'red'}>
            {r.consistent ? 'Consistent' : 'Problems found'}
          </Badge>
          <p className="text-xs text-slate-600">
            {r.database_studies} studies in the database, {r.pacs_studies} in the PACS. Missing in
            PACS: {r.missing_in_pacs.length}; UID mismatch: {r.uid_mismatch.length}; empty:{' '}
            {r.empty_in_pacs.length}; orphans in PACS: {r.orphans_in_pacs.length}.
          </p>
        </div>
      )}
    </Card>
  );
};

/** Operations page: scheduling intelligence, AI evaluation and data integrity. */
export const OperationsPage: React.FC = () => {
  const isAdmin = useAuthStore((s) => s.user?.role === 'admin');
  return (
    <div className="space-y-5">
      <header className="flex items-center gap-2">
        <Gauge className="h-6 w-6 text-blue-600" />
        <div>
          <h1 className="text-xl font-bold text-slate-900">Operations</h1>
          <p className="text-xs text-slate-500">
            Waiting list, capacity planning, clinic inventory and storage integrity.
          </p>
        </div>
      </header>
      <Inventory isAdmin={isAdmin} />
      <div className="grid gap-5 xl:grid-cols-2">
        <WaitingList />
        <WhatIf />
        <ModelCard />
        {isAdmin && <StorageCheck />}
      </div>
    </div>
  );
};
