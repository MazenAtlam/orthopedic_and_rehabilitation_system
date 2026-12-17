import { refreshSession } from './client';
import { useEffect, useState } from 'react';
import { API_BASE_URL } from './env';
import { queryClient } from './queryClient';
import { useAuthStore } from '../store/authStore';

/** Parse "event: x\ndata: {...}" blocks out of an SSE text buffer. */
export function parseSse(buffer: string): {
  events: { event: string; data: string }[];
  rest: string;
} {
  const blocks = buffer.split('\n\n');
  const rest = blocks.pop() ?? '';
  const events = blocks
    .map((block) => {
      const fields: Record<string, string> = {};
      block.split('\n').forEach((line) => {
        const i = line.indexOf(': ');
        if (i > 0 && !line.startsWith(':')) fields[line.slice(0, i)] = line.slice(i + 2);
      });
      return { event: fields.event ?? 'message', data: fields.data ?? '' };
    })
    .filter((e) => e.data);
  return { events, rest };
}

/**
 * Real-time sync (B3.1): keeps a Server-Sent Events stream open (fetch, so the
 * bearer token is sent) and refetches the views on screen when data changes.
 */
export function useLiveUpdates(): boolean {
  const token = useAuthStore((s) => s.accessToken);
  const [live, setLive] = useState(false);
  useEffect(() => {
    if (!token || typeof fetch === 'undefined' || typeof TextDecoder === 'undefined') return;
    const abort = new AbortController();
    let after: number | null = null;
    let timer: ReturnType<typeof setTimeout> | null = null;
    const refresh = () => {
      if (timer) clearTimeout(timer);
      timer = setTimeout(() => queryClient.invalidateQueries({ refetchType: 'active' }), 800);
    };
    const run = async () => {
      while (!abort.signal.aborted) {
        try {
          const url = `${API_BASE_URL}/events/stream${after !== null ? `?after=${after}` : ''}`;
          const res = await fetch(url, {
            headers: { Authorization: `Bearer ${token}` },
            credentials: 'include',
            signal: abort.signal,
          });
          if (res.status === 401) {
            if (abort.signal.aborted || useAuthStore.getState().accessToken !== token) return;
            setLive(false);
            await refreshSession(token);
            // The token dependency reconnects the stream with the new credentials.
            return;
          }
          if (!res.ok || !res.body) throw new Error(String(res.status));
          setLive(true);
          const reader = res.body.getReader();
          const decoder = new TextDecoder();
          let buffer = '';
          for (;;) {
            const { value, done } = await reader.read();
            if (done) break;
            const parsed = parseSse(buffer + decoder.decode(value, { stream: true }));
            buffer = parsed.rest;
            for (const e of parsed.events) {
              const body = JSON.parse(e.data) as { id?: number; after?: number };
              after = body.id ?? body.after ?? after;
              if (e.event === 'change') refresh();
            }
          }
        } catch {
          if (abort.signal.aborted) return;
          setLive(false);
          await new Promise((r) => setTimeout(r, 5000));
        }
      }
    };
    run();
    return () => {
      abort.abort();
      if (timer) clearTimeout(timer);
      setLive(false);
    };
  }, [token]);
  return live;
}
