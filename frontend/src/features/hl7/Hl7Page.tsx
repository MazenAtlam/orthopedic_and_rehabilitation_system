import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  AlertCircle,
  ArrowDownLeft,
  ArrowUpRight,
  Network,
  RefreshCw,
  Repeat,
  Send,
} from 'lucide-react';
import { extractApiError } from '../../api/client';
import { hl7Api } from '../../api/endpoints';
import { usePermissions } from '../../hooks/usePermissions';
import type { Hl7MessageSummary, Hl7Parsed, Hl7SegmentNode, Hl7Status } from '../../types';

const STATUS_STYLE: Record<Hl7Status, string> = {
  pending: 'bg-slate-100 text-slate-700',
  sent: 'bg-emerald-100 text-emerald-800',
  processed: 'bg-emerald-100 text-emerald-800',
  retrying: 'bg-amber-100 text-amber-800',
  error: 'bg-rose-100 text-rose-800',
  failed: 'bg-rose-200 text-rose-900',
  rejected: 'bg-rose-100 text-rose-800',
};

const SAMPLE = [
  'MSH|^~\\&|LAB|CU_ORTHO_REHAB|HCIS_EMR|CU_ORTHO_REHAB|20261215103000||ORU^R01^ORU_R01|LAB0001|P|2.5',
  'PID|1||P000001^^^HCIS^MR||Example^Nour||19930312|F',
  'OBR|1|ORD-1^HCIS_EMR|L-77^LAB|1988-5^C reactive protein^LN|||20261215090000||||||||||||||||LAB|F',
  'OBX|1|NM|1988-5^C reactive protein^LN||12.4|mg/L^mg/L^UCUM|0-5|H|||F|||20261215093000',
].join('\n');

/** One segment as a table of fields with their HL7 names (7.49). */
const SegmentTable: React.FC<{ segment: Hl7SegmentNode }> = ({ segment }) => (
  <details open className="border border-slate-200 rounded-lg">
    <summary className="cursor-pointer px-3 py-1.5 bg-slate-50 text-xs font-semibold text-slate-700">
      <span className="font-mono text-blue-700">{segment.segment}</span> — {segment.description}
    </summary>
    <table className="w-full text-[11px]">
      <tbody>
        {segment.fields.map((f) => (
          <tr key={f.position} className="border-t border-slate-100 align-top">
            <td className="px-3 py-1 font-mono text-slate-500 whitespace-nowrap">{f.position}</td>
            <td className="px-2 py-1 text-slate-600">{f.name}</td>
            <td className="px-2 py-1 font-mono text-slate-900 break-all">
              {f.components.length > 0 ? (
                <span>
                  {f.components.map((c, i) => (
                    <span key={i} title={`${f.position}-${i + 1}`}>
                      {i > 0 && <span className="text-slate-400">^</span>}
                      {c}
                    </span>
                  ))}
                </span>
              ) : (
                f.value
              )}
              {f.repetitions > 1 && (
                <span className="ml-1 text-slate-400">({f.repetitions} repetitions)</span>
              )}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  </details>
);

const ParsedView: React.FC<{ parsed: Hl7Parsed }> = ({ parsed }) => (
  <div className="space-y-2">
    <p className="text-xs text-slate-600">
      <span className="font-semibold">{parsed.message_type}</span> • control ID{' '}
      <span className="font-mono">{parsed.control_id}</span> • version {parsed.version}
    </p>
    {parsed.issues.length === 0 ? (
      <p className="text-xs text-emerald-700">
        Valid HL7 v2.5 message: the receiver would answer AA.
      </p>
    ) : (
      <ul className="text-xs space-y-0.5" aria-label="Validation problems">
        {parsed.issues.map((i, n) => (
          <li key={n} className={i.level === 'reject' ? 'text-rose-700' : 'text-amber-700'}>
            {i.level === 'reject' ? 'AR' : 'AE'} • {i.location}: {i.message} (code {i.code})
          </li>
        ))}
      </ul>
    )}
    {parsed.segments.map((s) => (
      <SegmentTable key={s.index} segment={s} />
    ))}
  </div>
);

export const Hl7Page: React.FC = () => {
  const { isAdmin } = usePermissions();
  const queryClient = useQueryClient();
  const [tab, setTab] = useState<'log' | 'inspect'>('log');
  const [status, setStatus] = useState('');
  const [direction, setDirection] = useState('');
  const [selected, setSelected] = useState<number | null>(null);
  const [pasted, setPasted] = useState(SAMPLE);

  const listQuery = useQuery({
    queryKey: ['hl7', 'list', status, direction],
    queryFn: async () =>
      (await hl7Api.list({ status: status || undefined, direction: direction || undefined })).data,
    refetchInterval: 15000,
  });
  const statsQuery = useQuery({
    queryKey: ['hl7', 'stats'],
    queryFn: async () => (await hl7Api.stats()).data,
    refetchInterval: 15000,
  });
  const detailQuery = useQuery({
    queryKey: ['hl7', 'detail', selected],
    queryFn: async () => (await hl7Api.get(selected as number)).data,
    enabled: selected !== null,
  });

  const refresh = () => queryClient.invalidateQueries({ queryKey: ['hl7'] });
  const retry = useMutation({ mutationFn: (id: number) => hl7Api.retry(id), onSuccess: refresh });
  const replay = useMutation({
    mutationFn: (id: number) => hl7Api.replay(id),
    onSuccess: (r) => {
      setSelected(r.data.message_id);
      refresh();
    },
  });
  const dispatch = useMutation({ mutationFn: () => hl7Api.dispatch(), onSuccess: refresh });
  const inspect = useMutation({ mutationFn: (raw: string) => hl7Api.inspect(raw) });
  const receive = useMutation({
    mutationFn: (raw: string) => hl7Api.receive(raw),
    onSuccess: refresh,
  });

  const out = statsQuery.data?.counts.outbound ?? {};
  const detail = detailQuery.data;
  const actionError = retry.error || replay.error || dispatch.error;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900 flex items-center gap-2">
            <Network className="w-6 h-6 text-blue-600" /> HL7 v2.5 Interface
          </h1>
          <p className="text-sm text-slate-500">
            Messages sent to and received from the RIS/LIS over MLLP, with acknowledgments, retry
            and replay. Receiver:{' '}
            <span className="font-mono">
              {statsQuery.data?.receiver ?? 'not configured (messages are queued)'}
            </span>
          </p>
        </div>
        <div role="tablist" className="flex gap-1">
          {(
            [
              ['log', 'Message log & retry'],
              ['inspect', 'Inspector'],
            ] as const
          ).map(([id, label]) => (
            <button
              key={id}
              role="tab"
              type="button"
              aria-selected={tab === id}
              onClick={() => setTab(id)}
              className={`px-3 py-1.5 rounded-lg text-sm ${
                tab === id
                  ? 'bg-blue-600 text-white'
                  : 'bg-white border border-slate-300 text-slate-700'
              }`}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      {tab === 'log' && (
        <>
          <div
            className="grid grid-cols-2 sm:grid-cols-5 gap-3"
            aria-label="Outbound message counts"
          >
            {(['sent', 'pending', 'retrying', 'error', 'failed'] as Hl7Status[]).map((s) => (
              <div key={s} className="bg-white rounded-xl border border-slate-200 p-3">
                <p className="text-[11px] uppercase tracking-wide text-slate-500">{s}</p>
                <p className="text-xl font-bold text-slate-900">{out[s] ?? 0}</p>
              </div>
            ))}
          </div>

          <div className="grid lg:grid-cols-5 gap-4 items-start">
            <section className="lg:col-span-2 bg-white rounded-xl border border-slate-200 p-3 space-y-2">
              <div className="flex flex-wrap items-center gap-2">
                <select
                  aria-label="Direction"
                  value={direction}
                  onChange={(e) => setDirection(e.target.value)}
                  className="px-2 py-1 border border-slate-300 rounded-lg text-xs"
                >
                  <option value="">All directions</option>
                  <option value="outbound">Sent</option>
                  <option value="inbound">Received</option>
                </select>
                <select
                  aria-label="Status"
                  value={status}
                  onChange={(e) => setStatus(e.target.value)}
                  className="px-2 py-1 border border-slate-300 rounded-lg text-xs"
                >
                  <option value="">All statuses</option>
                  {Object.keys(STATUS_STYLE).map((s) => (
                    <option key={s} value={s}>
                      {s}
                    </option>
                  ))}
                </select>
                <button
                  type="button"
                  onClick={refresh}
                  className="p-1.5 rounded border border-slate-300"
                  aria-label="Refresh"
                >
                  <RefreshCw className="w-3.5 h-3.5" />
                </button>
                {isAdmin && (
                  <button
                    type="button"
                    onClick={() => dispatch.mutate()}
                    disabled={!statsQuery.data?.receiver || dispatch.isPending}
                    className="ml-auto flex items-center gap-1 px-2 py-1 rounded-lg bg-blue-600 text-white text-xs disabled:opacity-50"
                  >
                    <Send className="w-3.5 h-3.5" /> Send queued now
                  </button>
                )}
              </div>
              {listQuery.isError && (
                <p role="alert" className="text-xs text-rose-700">
                  {extractApiError(listQuery.error, 'Could not load messages.')}
                </p>
              )}
              <ul
                className="divide-y divide-slate-100 max-h-[560px] overflow-y-auto"
                aria-label="HL7 messages"
              >
                {(listQuery.data ?? []).map((m: Hl7MessageSummary) => (
                  <li key={m.message_id}>
                    <button
                      type="button"
                      onClick={() => setSelected(m.message_id)}
                      className={`w-full text-left px-2 py-2 rounded ${
                        selected === m.message_id ? 'bg-blue-50' : 'hover:bg-slate-50'
                      }`}
                    >
                      <div className="flex items-center gap-2 text-xs">
                        {m.direction === 'outbound' ? (
                          <ArrowUpRight className="w-3.5 h-3.5 text-blue-600" aria-label="sent" />
                        ) : (
                          <ArrowDownLeft
                            className="w-3.5 h-3.5 text-violet-600"
                            aria-label="received"
                          />
                        )}
                        <span className="font-mono font-semibold">{m.message_type}</span>
                        <span
                          className={`px-1.5 py-0.5 rounded text-[10px] ${STATUS_STYLE[m.status]}`}
                        >
                          {m.status}
                        </span>
                        {m.ack_code && (
                          <span className="text-[10px] font-mono text-slate-500">
                            ACK {m.ack_code}
                          </span>
                        )}
                        {m.replay_of && (
                          <span className="text-[10px] text-slate-500">
                            replay of #{m.replay_of}
                          </span>
                        )}
                      </div>
                      <p className="text-[11px] text-slate-500 mt-0.5">
                        #{m.message_id} • {m.trigger ?? '—'} •{' '}
                        {m.created_at ? new Date(m.created_at).toLocaleString() : ''}
                        {m.attempts > 0 && ` • ${m.attempts} attempt${m.attempts > 1 ? 's' : ''}`}
                      </p>
                    </button>
                  </li>
                ))}
                {listQuery.data?.length === 0 && (
                  <li className="text-xs text-slate-500 p-2">No messages yet.</li>
                )}
              </ul>
            </section>

            <section
              className="lg:col-span-3 bg-white rounded-xl border border-slate-200 p-4 space-y-3"
              aria-label="Message detail"
            >
              {!detail && (
                <p className="text-sm text-slate-500">
                  Select a message to inspect its segments and ACK.
                </p>
              )}
              {detail && (
                <>
                  <div className="flex flex-wrap items-center gap-2">
                    <h2 className="font-semibold text-slate-900">
                      #{detail.message_id} {detail.message_type}
                    </h2>
                    <span
                      className={`px-1.5 py-0.5 rounded text-[11px] ${STATUS_STYLE[detail.status]}`}
                    >
                      {detail.status}
                    </span>
                    {isAdmin && detail.direction === 'outbound' && (
                      <span className="ml-auto flex gap-2">
                        {detail.status !== 'sent' && (
                          <button
                            type="button"
                            onClick={() => retry.mutate(detail.message_id)}
                            className="flex items-center gap-1 px-2 py-1 rounded-lg border border-slate-300 text-xs"
                          >
                            <RefreshCw className="w-3.5 h-3.5" /> Retry
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => replay.mutate(detail.message_id)}
                          className="flex items-center gap-1 px-2 py-1 rounded-lg border border-slate-300 text-xs"
                        >
                          <Repeat className="w-3.5 h-3.5" /> Replay as new
                        </button>
                      </span>
                    )}
                  </div>
                  {detail.last_error && (
                    <p className="flex items-start gap-1.5 text-xs text-rose-700">
                      <AlertCircle className="w-3.5 h-3.5 shrink-0 mt-0.5" /> {detail.last_error}
                    </p>
                  )}
                  {actionError && (
                    <p role="alert" className="text-xs text-rose-700">
                      {extractApiError(actionError, 'The action failed.')}
                    </p>
                  )}
                  <pre className="bg-slate-950 text-emerald-200 text-[11px] p-3 rounded-lg overflow-x-auto whitespace-pre">
                    {detail.raw.replace(/\r/g, '\n')}
                  </pre>
                  {'error' in detail.parsed ? (
                    <p className="text-xs text-rose-700">{detail.parsed.error}</p>
                  ) : (
                    <ParsedView parsed={detail.parsed} />
                  )}
                  {detail.ack_parsed && (
                    <div className="space-y-2">
                      <h3 className="text-sm font-semibold text-slate-800">
                        {detail.direction === 'outbound' ? 'Acknowledgment received' : 'Reply sent'}
                      </h3>
                      {detail.ack_parsed.map((s) => (
                        <SegmentTable key={s.index} segment={s} />
                      ))}
                    </div>
                  )}
                </>
              )}
            </section>
          </div>
        </>
      )}

      {tab === 'inspect' && (
        <div className="grid lg:grid-cols-2 gap-4 items-start">
          <section className="bg-white rounded-xl border border-slate-200 p-4 space-y-2">
            <label htmlFor="hl7-raw" className="text-sm font-semibold text-slate-800">
              Paste an HL7 v2 message (one segment per line)
            </label>
            <textarea
              id="hl7-raw"
              value={pasted}
              onChange={(e) => setPasted(e.target.value)}
              rows={12}
              spellCheck={false}
              className="w-full font-mono text-[11px] border border-slate-300 rounded-lg p-2"
            />
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => inspect.mutate(pasted)}
                className="px-3 py-1.5 rounded-lg bg-blue-600 text-white text-sm"
              >
                Parse & validate
              </button>
              {isAdmin && (
                <button
                  type="button"
                  onClick={() => receive.mutate(pasted)}
                  className="px-3 py-1.5 rounded-lg border border-slate-300 text-sm"
                  title="Process it as if it arrived over MLLP and show the reply"
                >
                  Receive as inbound
                </button>
              )}
            </div>
            {(inspect.error || receive.error) && (
              <p role="alert" className="text-xs text-rose-700">
                {extractApiError(
                  inspect.error || receive.error,
                  'The message could not be parsed.',
                )}
              </p>
            )}
            {receive.data && (
              <div className="space-y-1">
                <p className="text-xs font-semibold text-slate-700">
                  Reply sent back to the sender
                </p>
                <pre className="bg-slate-950 text-emerald-200 text-[11px] p-3 rounded-lg overflow-x-auto">
                  {receive.data.data.reply.replace(/\r/g, '\n')}
                </pre>
              </div>
            )}
          </section>
          <section
            className="bg-white rounded-xl border border-slate-200 p-4"
            aria-label="Parsed message"
          >
            {inspect.data ? (
              <ParsedView parsed={inspect.data.data} />
            ) : receive.data ? (
              <ParsedView parsed={receive.data.data.parsed} />
            ) : (
              <p className="text-sm text-slate-500">
                The parsed segments, field names, components and validation result appear here.
              </p>
            )}
          </section>
        </div>
      )}
    </div>
  );
};
