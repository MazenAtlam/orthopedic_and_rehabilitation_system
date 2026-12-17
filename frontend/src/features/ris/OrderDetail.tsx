import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { recordApi } from '../../api/endpoints';
import { useAuthStore } from '../../store/authStore';
import type { ClinicalOrder, OrderStatus } from '../../types/clinical';
import { Badge, Card, ErrorNote, buttonClass, ghostButtonClass, inputClass } from '../record/ui';

const STATUS_TONE: Record<OrderStatus, 'slate' | 'blue' | 'green' | 'amber' | 'red'> = {
  requested: 'amber',
  scheduled: 'blue',
  arrived: 'blue',
  in_progress: 'blue',
  completed: 'green',
  reported: 'green',
  cancelled: 'red',
};

export const StatusBadge: React.FC<{ status: OrderStatus }> = ({ status }) => (
  <Badge tone={STATUS_TONE[status]}>{status.replace('_', ' ')}</Badge>
);

// Next steps offered per state; the server enforces the same machine.
const NEXT: Record<string, OrderStatus[]> = {
  'imaging:requested': ['scheduled'],
  'imaging:scheduled': ['arrived'],
  'imaging:arrived': ['in_progress'],
  'imaging:in_progress': ['completed'],
  'lab:requested': ['in_progress'],
  'lab:scheduled': ['in_progress'],
  'rehab:requested': ['scheduled'],
  'rehab:scheduled': ['in_progress'],
  'rehab:in_progress': ['completed'],
};
const CANCELLABLE: OrderStatus[] = ['requested', 'scheduled', 'arrived'];

/** One order: status timeline, RIS actions, lab results and the radiology report. */
export const OrderDetail: React.FC<{ orderId: number }> = ({ orderId }) => {
  const qc = useQueryClient();
  const user = useAuthStore((s) => s.user);
  const isStaff = user?.role === 'staff';
  const isRadiologist = user?.staff_type === 'radiologist';
  const canDraft = isRadiologist || user?.staff_type === 'doctor';
  const order = useQuery({
    queryKey: ['order', orderId],
    queryFn: async () => (await recordApi.order(orderId)).data,
  });
  const radiologists = useQuery({
    queryKey: ['radiologists'],
    queryFn: async () => (await recordApi.radiologists()).data,
    enabled: isStaff,
  });
  const refresh = (data?: ClinicalOrder) => {
    if (data) qc.setQueryData(['order', orderId], data);
    qc.invalidateQueries({ queryKey: ['orders'] });
    qc.invalidateQueries({ queryKey: ['record'] });
    qc.invalidateQueries({ queryKey: ['ris-dashboard'] });
  };

  const [schedule, setSchedule] = useState({ scheduled_at: '', device: '', radiologist_id: '' });
  const [reason, setReason] = useState('');
  const move = useMutation({
    mutationFn: async (status: OrderStatus) => {
      const body: Record<string, unknown> = { status };
      if (status === 'scheduled') {
        body.scheduled_at = schedule.scheduled_at
          ? new Date(schedule.scheduled_at).toISOString()
          : '';
        body.device = schedule.device;
        if (schedule.radiologist_id) body.radiologist_id = Number(schedule.radiologist_id);
      }
      if (status === 'cancelled') body.reason = reason;
      return (await recordApi.setOrderStatus(orderId, body)).data;
    },
    onSuccess: refresh,
  });

  const [result, setResult] = useState({ value: '', unit: '', final: true });
  const addResult = useMutation({
    mutationFn: () =>
      recordApi.addResult(orderId, {
        value: result.value,
        unit: result.unit || null,
        final: result.final,
      }),
    onSuccess: () => {
      setResult({ value: '', unit: '', final: true });
      qc.invalidateQueries({ queryKey: ['order', orderId] });
      refresh();
    },
  });

  const [report, setReport] = useState<Record<string, string> | null>(null);
  const saveReport = useMutation({
    mutationFn: async (sign: boolean) =>
      (await recordApi.saveReport(orderId, { ...(report ?? {}), sign })).data,
    onSuccess: (data) => {
      setReport(null);
      refresh(data);
    },
  });

  const o = order.data;
  if (order.isError) return <ErrorNote error={order.error} fallback="Could not load the order." />;
  if (!o) return <p className="text-xs text-slate-500">Loading order...</p>;
  const next = NEXT[`${o.category}:${o.status}`] ?? [];
  const reportFields = report ?? {
    indication: o.report?.indication ?? o.indication ?? '',
    technique: o.report?.technique ?? '',
    findings: o.report?.findings ?? '',
    impression: o.report?.impression ?? '',
  };
  const editingReport = report !== null;

  return (
    <div className="space-y-3">
      <Card
        title={`${o.display}`}
        action={
          <span className="flex items-center gap-2">
            {o.priority !== 'routine' && <Badge tone="red">{o.priority}</Badge>}
            <StatusBadge status={o.status} />
          </span>
        }
      >
        <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-xs sm:grid-cols-3">
          <div>
            <dt className="text-slate-500">Patient</dt>
            <dd>
              {o.patient_name} {o.mrn && <span className="text-slate-500">({o.mrn})</span>}
            </dd>
          </div>
          <div>
            <dt className="text-slate-500">LOINC</dt>
            <dd>{o.code}</dd>
          </div>
          {o.accession_number && (
            <div>
              <dt className="text-slate-500">Accession</dt>
              <dd className="font-mono">{o.accession_number}</dd>
            </div>
          )}
          <div>
            <dt className="text-slate-500">Ordered by</dt>
            <dd>{o.ordered_by_name ?? '—'}</dd>
          </div>
          {o.category === 'imaging' && (
            <>
              <div>
                <dt className="text-slate-500">Modality / body part</dt>
                <dd>
                  {o.modality} / {o.body_part}
                </dd>
              </div>
              <div>
                <dt className="text-slate-500">Device / duration</dt>
                <dd>
                  {o.device ?? '—'} / {o.duration_minutes} min
                </dd>
              </div>
              <div>
                <dt className="text-slate-500">Radiologist</dt>
                <dd>{o.radiologist_name ?? '—'}</dd>
              </div>
              <div>
                <dt className="text-slate-500">Technologist</dt>
                <dd>{o.technologist_name ?? '—'}</dd>
              </div>
            </>
          )}
          {o.scheduled_at && (
            <div>
              <dt className="text-slate-500">Scheduled</dt>
              <dd>{new Date(o.scheduled_at).toLocaleString()}</dd>
            </div>
          )}
          {o.scan_id && (
            <div>
              <dt className="text-slate-500">Images</dt>
              <dd>
                <Link className="text-blue-600 underline" to="/dicom-viewer">
                  Study #{o.scan_id} in PACS
                </Link>
              </dd>
            </div>
          )}
        </dl>
        {o.indication && (
          <p className="text-xs">
            <span className="text-slate-500">Indication:</span> {o.indication}
          </p>
        )}
        {o.cancel_reason && <p className="text-xs text-rose-700">Cancelled: {o.cancel_reason}</p>}
        <ol className="flex flex-wrap gap-1 text-[11px] text-slate-600" aria-label="Status history">
          {(o.history ?? []).map((h, i) => (
            <li key={i} className="rounded bg-slate-100 px-1.5 py-0.5">
              {h.to_status.replace('_', ' ')} · {new Date(h.changed_at).toLocaleString()}
            </li>
          ))}
        </ol>

        {isStaff && (next.length > 0 || CANCELLABLE.includes(o.status)) && (
          <div className="space-y-2 border-t border-slate-100 pt-2">
            {next.includes('scheduled') && (
              <div className="grid gap-2 sm:grid-cols-3">
                <input
                  type="datetime-local"
                  className={inputClass}
                  aria-label="Scheduled time"
                  value={schedule.scheduled_at}
                  onChange={(e) => setSchedule({ ...schedule, scheduled_at: e.target.value })}
                />
                {o.category === 'imaging' && (
                  <>
                    <input
                      className={inputClass}
                      aria-label="Device"
                      placeholder="Device / room (e.g. CT-1)"
                      value={schedule.device}
                      onChange={(e) => setSchedule({ ...schedule, device: e.target.value })}
                    />
                    <select
                      className={inputClass}
                      aria-label="Radiologist"
                      value={schedule.radiologist_id}
                      onChange={(e) => setSchedule({ ...schedule, radiologist_id: e.target.value })}
                    >
                      <option value="">Assign radiologist…</option>
                      {(radiologists.data ?? []).map((r) => (
                        <option key={r.staff_id} value={r.staff_id}>
                          {r.full_name}
                        </option>
                      ))}
                    </select>
                  </>
                )}
              </div>
            )}
            <div className="flex flex-wrap items-center gap-2">
              {next.map((status) => (
                <button
                  key={status}
                  type="button"
                  className={buttonClass}
                  disabled={move.isPending}
                  onClick={() => move.mutate(status)}
                >
                  Mark {status.replace('_', ' ')}
                </button>
              ))}
              {CANCELLABLE.includes(o.status) && (
                <>
                  <input
                    className={`${inputClass} w-48`}
                    aria-label="Cancellation reason"
                    placeholder="Cancellation reason"
                    value={reason}
                    onChange={(e) => setReason(e.target.value)}
                  />
                  <button
                    type="button"
                    className={ghostButtonClass}
                    disabled={!reason.trim() || move.isPending}
                    onClick={() => move.mutate('cancelled')}
                  >
                    Cancel order
                  </button>
                </>
              )}
            </div>
            <ErrorNote error={move.error} />
          </div>
        )}
      </Card>

      {o.category === 'lab' && (
        <Card title="Results">
          <table className="w-full text-xs">
            <thead className="text-left text-slate-500">
              <tr>
                <th className="py-1">Value</th>
                <th>Reference</th>
                <th>Flag</th>
                <th>Status</th>
                <th>Source</th>
              </tr>
            </thead>
            <tbody>
              {(o.results ?? []).map((r) => (
                <tr key={r.observation_id} className="border-t border-slate-100">
                  <td className="py-1 font-semibold">
                    {r.value_numeric} {r.unit}
                    {r.original_value && (
                      <span className="block font-normal text-slate-500">
                        entered {r.original_value} {r.original_unit}
                      </span>
                    )}
                  </td>
                  <td>
                    {r.reference_low}–{r.reference_high} {r.unit}
                  </td>
                  <td>
                    <Badge tone={r.flag === 'N' ? 'green' : 'red'}>
                      {r.flag === 'H' ? 'High' : r.flag === 'L' ? 'Low' : 'Normal'}
                    </Badge>
                  </td>
                  <td>{r.status}</td>
                  <td>{r.source}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {isStaff && ['in_progress', 'completed'].includes(o.status) && (
            <form
              className="flex flex-wrap items-center gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                addResult.mutate();
              }}
            >
              <input
                className={`${inputClass} w-28`}
                type="number"
                step="any"
                aria-label="Result value"
                required
                value={result.value}
                onChange={(e) => setResult({ ...result, value: e.target.value })}
              />
              <input
                className={`${inputClass} w-28`}
                aria-label="Unit"
                placeholder="Unit"
                value={result.unit}
                onChange={(e) => setResult({ ...result, unit: e.target.value })}
              />
              <label className="inline-flex items-center gap-1 text-xs">
                <input
                  type="checkbox"
                  checked={result.final}
                  onChange={(e) => setResult({ ...result, final: e.target.checked })}
                />
                Final
              </label>
              <button className={buttonClass} disabled={addResult.isPending}>
                Record result
              </button>
            </form>
          )}
          <ErrorNote error={addResult.error} />
        </Card>
      )}

      {o.category === 'imaging' && (
        <Card
          title="Radiology report"
          action={
            o.report && (
              <Badge tone={o.report.status === 'preliminary' ? 'amber' : 'green'}>
                {o.report.status}
              </Badge>
            )
          }
        >
          {!editingReport && o.report && (
            <div className="space-y-1.5 text-sm">
              {(['indication', 'technique', 'findings', 'impression'] as const).map((key) =>
                o.report?.[key] ? (
                  <p key={key}>
                    <span className="block text-[11px] font-semibold uppercase text-slate-500">
                      {key}
                    </span>
                    {o.report[key]}
                  </p>
                ) : null,
              )}
              {o.report.signed_by_name && (
                <p className="text-[11px] text-slate-500">
                  Signed by {o.report.signed_by_name} on{' '}
                  {new Date(o.report.signed_at ?? '').toLocaleString()}
                </p>
              )}
            </div>
          )}
          {!o.report && !editingReport && (
            <p className="text-xs text-slate-500">
              {['completed', 'reported'].includes(o.status)
                ? 'Not reported yet.'
                : 'The report is written after the images are acquired.'}
            </p>
          )}
          {isStaff &&
            canDraft &&
            ['completed', 'reported'].includes(o.status) &&
            !editingReport && (
              <button
                type="button"
                className={ghostButtonClass}
                onClick={() => setReport(reportFields)}
              >
                {o.report
                  ? o.report.status === 'preliminary'
                    ? 'Edit draft'
                    : 'Amend'
                  : 'Write report'}
              </button>
            )}
          {editingReport && (
            <form className="space-y-2" onSubmit={(e) => e.preventDefault()}>
              {(['indication', 'technique', 'findings', 'impression'] as const).map((key) => (
                <label key={key} className="block text-xs font-medium capitalize text-slate-700">
                  {key}
                  <textarea
                    className={`${inputClass} mt-1`}
                    rows={key === 'findings' ? 4 : 2}
                    required={key === 'findings' || key === 'impression'}
                    value={reportFields[key]}
                    onChange={(e) => setReport({ ...reportFields, [key]: e.target.value })}
                  />
                </label>
              ))}
              <div className="flex flex-wrap gap-2">
                {o.report?.status !== 'final' && o.report?.status !== 'amended' && (
                  <button
                    type="button"
                    className={ghostButtonClass}
                    disabled={saveReport.isPending}
                    onClick={() => saveReport.mutate(false)}
                  >
                    Save preliminary
                  </button>
                )}
                {isRadiologist && (
                  <button
                    type="button"
                    className={buttonClass}
                    disabled={saveReport.isPending}
                    onClick={() => saveReport.mutate(true)}
                  >
                    Sign final report (sends ORU^R01)
                  </button>
                )}
                <button type="button" className={ghostButtonClass} onClick={() => setReport(null)}>
                  Close
                </button>
              </div>
            </form>
          )}
          <ErrorNote error={saveReport.error} />
        </Card>
      )}
    </div>
  );
};
