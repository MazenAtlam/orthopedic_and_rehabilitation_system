import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { ClipboardList } from 'lucide-react';
import { recordApi } from '../../api/endpoints';
import { useAuthStore } from '../../store/authStore';
import { Card, Empty, ErrorNote, inputClass } from '../record/ui';
import { OrderDetail, StatusBadge } from './OrderDetail';

const STATUSES = [
  'requested',
  'scheduled',
  'arrived',
  'in_progress',
  'completed',
  'reported',
  'cancelled',
] as const;

/** RIS: modality worklist (4.10), order workflow and the department dashboard (4.15-4.20). */
export const RisPage: React.FC = () => {
  const user = useAuthStore((s) => s.user);
  const [filters, setFilters] = useState({
    category: 'imaging',
    status: 'requested,scheduled,arrived,in_progress,completed',
    modality: '',
    mine: false,
  });
  const [selected, setSelected] = useState<number | null>(null);
  const params: Record<string, string> = { category: filters.category, status: filters.status };
  if (filters.modality) params.modality = filters.modality;
  if (filters.mine) params.mine = '1';
  const worklist = useQuery({
    queryKey: ['orders', params],
    queryFn: async () => (await recordApi.orders(params)).data,
    refetchInterval: 15000,
  });
  const dashboard = useQuery({
    queryKey: ['ris-dashboard'],
    queryFn: async () => (await recordApi.risDashboard()).data,
  });
  const d = dashboard.data;

  return (
    <div className="space-y-5">
      <header className="flex items-center gap-2">
        <ClipboardList className="w-6 h-6 text-blue-600" />
        <div>
          <h1 className="text-xl font-bold text-slate-900">Radiology & Orders Worklist (RIS)</h1>
          <p className="text-xs text-slate-500">
            Requested → Scheduled → Arrived → In progress → Completed → Reported. Studies uploaded
            with the order&apos;s accession number complete it automatically (PACS broker).
          </p>
        </div>
      </header>

      {d && (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Card title="Imaging orders">
            <p className="text-2xl font-bold">{d.total}</p>
            <p className="text-[11px] text-slate-500">
              {STATUSES.filter((s) => d.by_status[s])
                .map((s) => `${d.by_status[s]} ${s.replace('_', ' ')}`)
                .join(' · ')}
            </p>
          </Card>
          <Card title="Mean turnaround">
            <p className="text-2xl font-bold">
              {d.mean_turnaround_hours != null ? `${d.mean_turnaround_hours} h` : '—'}
            </p>
            <p className="text-[11px] text-slate-500">
              request → signed report, {d.reported_count} reported
            </p>
          </Card>
          <Card title="By modality">
            <p className="text-sm">
              {Object.entries(d.by_modality)
                .map(([m, n]) => `${m}: ${n}`)
                .join(' · ') || '—'}
            </p>
          </Card>
          <Card title="Revenue by device (EGP)">
            <p className="text-sm">
              {Object.entries(d.revenue_by_device)
                .map(([m, n]) => `${m}: ${n.toLocaleString()}`)
                .join(' · ') || '—'}
            </p>
          </Card>
        </div>
      )}
      <ErrorNote error={dashboard.error} />

      <div className="grid gap-4 lg:grid-cols-[2fr_3fr]">
        <Card title="Worklist">
          <div className="grid gap-2 sm:grid-cols-2">
            <select
              className={inputClass}
              aria-label="Category"
              value={filters.category}
              onChange={(e) => setFilters({ ...filters, category: e.target.value })}
            >
              <option value="imaging">Imaging</option>
              <option value="lab">Laboratory</option>
              <option value="rehab">Rehabilitation</option>
            </select>
            <select
              className={inputClass}
              aria-label="Status"
              value={filters.status}
              onChange={(e) => setFilters({ ...filters, status: e.target.value })}
            >
              <option value="requested,scheduled,arrived,in_progress,completed">Open</option>
              {STATUSES.map((s) => (
                <option key={s} value={s}>
                  {s.replace('_', ' ')}
                </option>
              ))}
            </select>
            {filters.category === 'imaging' && (
              <select
                className={inputClass}
                aria-label="Modality"
                value={filters.modality}
                onChange={(e) => setFilters({ ...filters, modality: e.target.value })}
              >
                <option value="">All modalities</option>
                <option value="DX">DX (radiograph)</option>
                <option value="CT">CT</option>
                <option value="MR">MR</option>
              </select>
            )}
            {user?.staff_type === 'radiologist' && (
              <label className="inline-flex items-center gap-1.5 text-xs">
                <input
                  type="checkbox"
                  checked={filters.mine}
                  onChange={(e) => setFilters({ ...filters, mine: e.target.checked })}
                />
                Assigned to me
              </label>
            )}
          </div>
          <ErrorNote error={worklist.error} />
          {(worklist.data ?? []).length === 0 && <Empty>No orders match.</Empty>}
          <ul className="divide-y divide-slate-100">
            {(worklist.data ?? []).map((o) => (
              <li key={o.order_id}>
                <button
                  type="button"
                  onClick={() => setSelected(o.order_id)}
                  className={`w-full py-2 text-left text-sm hover:bg-slate-50 ${
                    selected === o.order_id ? 'bg-blue-50' : ''
                  }`}
                >
                  <span className="flex items-center justify-between gap-2">
                    <span className="font-medium">
                      {o.priority !== 'routine' && (
                        <span className="mr-1 text-rose-600 uppercase text-[11px]">
                          {o.priority}
                        </span>
                      )}
                      {o.display}
                    </span>
                    <StatusBadge status={o.status} />
                  </span>
                  <span className="text-[11px] text-slate-500">
                    {o.patient_name} ({o.mrn}) ·{' '}
                    {o.scheduled_at
                      ? `scheduled ${new Date(o.scheduled_at).toLocaleString()}`
                      : `ordered ${new Date(o.ordered_at).toLocaleDateString()}`}
                    {o.accession_number && ` · ${o.accession_number}`}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </Card>
        <div>
          {selected ? (
            <OrderDetail orderId={selected} />
          ) : (
            <Empty>Select an order from the worklist.</Empty>
          )}
        </div>
      </div>
    </div>
  );
};
