import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { Inbox, RefreshCw } from 'lucide-react';
import { extractApiError } from '../../api/client';
import { authApi } from '../../api/endpoints';
import { formatDateTime } from '../../utils/formatters';

/**
 * Development mailbox: the account emails the backend sent while no SMTP
 * server is configured. The backend serves it only in demo/testing mode.
 */
export const DevMailboxPage: React.FC = () => {
  const [selected, setSelected] = useState<string | null>(null);
  const query = useQuery({
    queryKey: ['dev-mailbox'],
    queryFn: async () => (await authApi.devMailbox()).data.messages,
    refetchInterval: 5000,
  });
  const messages = query.data ?? [];
  const current = messages.find((m) => m.id === selected) ?? messages[0];

  return (
    <div className="min-h-screen bg-slate-50 p-6">
      <div className="max-w-6xl mx-auto space-y-4">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-3">
            <Inbox className="w-7 h-7 text-blue-600" />
            <div>
              <h1 className="text-xl font-bold text-slate-900">Development mailbox</h1>
              <p className="text-xs text-slate-500">
                Emails kept by the backend outbox. With SMTP_* set in .env they also reach real
                inboxes.
              </p>
            </div>
          </div>
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => query.refetch()}
              className="flex items-center gap-1.5 text-xs text-slate-600 hover:text-slate-900"
            >
              <RefreshCw className="w-3.5 h-3.5" /> Refresh
            </button>
            <Link to="/login" className="text-xs text-blue-600 font-medium hover:underline">
              Sign in
            </Link>
          </div>
        </div>

        {query.isError && (
          <p role="alert" className="text-sm text-rose-600">
            {extractApiError(query.error, 'The development mailbox is not available.')}
          </p>
        )}

        <div className="grid lg:grid-cols-3 gap-4">
          <ul className="bg-white border border-slate-200 rounded-xl divide-y divide-slate-100 max-h-[75vh] overflow-y-auto">
            {messages.length === 0 && (
              <li className="p-4 text-sm text-slate-500">No emails yet.</li>
            )}
            {messages.map((m) => (
              <li key={m.id}>
                <button
                  type="button"
                  onClick={() => setSelected(m.id)}
                  className={`w-full text-left p-3 hover:bg-slate-50 ${
                    current?.id === m.id ? 'bg-blue-50' : ''
                  }`}
                >
                  <p className="text-sm font-medium text-slate-900 truncate">{m.subject}</p>
                  <p className="text-xs text-slate-500 truncate">To: {m.to}</p>
                  <p className="text-[11px] text-slate-400">
                    {formatDateTime(m.sent_at)} • {m.delivered_via}
                  </p>
                </button>
              </li>
            ))}
          </ul>
          <div className="lg:col-span-2 bg-white border border-slate-200 rounded-xl overflow-hidden min-h-[60vh]">
            {current ? (
              <iframe
                title={`Email: ${current.subject}`}
                // Links open in this tab, like clicking the button in a mail app.
                srcDoc={current.html.replace('<html>', '<html><head><base target="_top"></head>')}
                sandbox="allow-top-navigation-by-user-activation"
                className="w-full h-[70vh] border-0"
              />
            ) : (
              <p className="p-6 text-sm text-slate-500">Select an email.</p>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
