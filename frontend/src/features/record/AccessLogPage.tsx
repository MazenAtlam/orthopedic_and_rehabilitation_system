import React, { useState } from 'react';
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { ScrollText } from 'lucide-react';
import { recordApi } from '../../api/endpoints';
import { Card, Empty, ErrorNote, ghostButtonClass, inputClass } from './ui';

/** Admin access-log viewer (3.20): who did what to which record, and when. */
export const AccessLogPage: React.FC = () => {
  const [filters, setFilters] = useState({ action: '', resource: '', from: '', to: '' });
  const [page, setPage] = useState(1);
  const params: Record<string, string | number> = { page };
  Object.entries(filters).forEach(([k, v]) => {
    if (v) params[k] = v;
  });
  const log = useQuery({
    queryKey: ['access-log', params],
    queryFn: async () => (await recordApi.accessLog(params)).data,
    placeholderData: keepPreviousData,
  });
  const pages = log.data ? Math.max(Math.ceil(log.data.total / 50), 1) : 1;
  const set = (key: keyof typeof filters, value: string) => {
    setFilters({ ...filters, [key]: value });
    setPage(1);
  };

  return (
    <div className="space-y-5">
      <header className="flex items-center gap-2">
        <ScrollText className="h-6 w-6 text-blue-600" />
        <div>
          <h1 className="text-xl font-bold text-slate-900">Access Log</h1>
          <p className="text-xs text-slate-500">
            Append-only audit trail of reads and changes to patient data. Viewing it is itself
            logged.
          </p>
        </div>
      </header>
      <Card title={`Entries (${log.data?.total ?? 0})`}>
        <div className="grid gap-2 sm:grid-cols-4">
          <input
            className={inputClass}
            aria-label="Action starts with"
            placeholder="Action (e.g. report, fhir)"
            value={filters.action}
            onChange={(e) => set('action', e.target.value)}
          />
          <input
            className={inputClass}
            aria-label="Resource contains"
            placeholder="Resource (e.g. patient/1)"
            value={filters.resource}
            onChange={(e) => set('resource', e.target.value)}
          />
          <input
            className={inputClass}
            type="date"
            aria-label="From"
            value={filters.from}
            onChange={(e) => set('from', e.target.value)}
          />
          <input
            className={inputClass}
            type="date"
            aria-label="To"
            value={filters.to}
            onChange={(e) => set('to', e.target.value)}
          />
        </div>
        <ErrorNote error={log.error} />
        {log.data && log.data.items.length === 0 && <Empty>No entries match.</Empty>}
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead className="text-left text-slate-500">
              <tr>
                <th className="py-1.5">When</th>
                <th>User</th>
                <th>Action</th>
                <th>Resource</th>
                <th>IP</th>
              </tr>
            </thead>
            <tbody>
              {(log.data?.items ?? []).map((e) => (
                <tr key={e.log_id} className="border-t border-slate-100">
                  <td className="whitespace-nowrap py-1.5">
                    {new Date(e.created_at).toLocaleString()}
                  </td>
                  <td>{e.email ?? (e.user_id ? `#${e.user_id}` : 'system')}</td>
                  <td className="font-mono">{e.action}</td>
                  <td className="font-mono">{e.resource}</td>
                  <td>{e.ip_address ?? '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="flex items-center gap-2 text-xs">
          <button
            type="button"
            className={ghostButtonClass}
            disabled={page <= 1}
            onClick={() => setPage(page - 1)}
          >
            Previous
          </button>
          <span>
            Page {page} of {pages}
          </span>
          <button
            type="button"
            className={ghostButtonClass}
            disabled={page >= pages}
            onClick={() => setPage(page + 1)}
          >
            Next
          </button>
        </div>
      </Card>
    </div>
  );
};
