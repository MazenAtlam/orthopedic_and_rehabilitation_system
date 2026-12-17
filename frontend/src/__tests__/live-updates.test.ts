import { parseSse } from '../api/liveUpdates';

it('parses complete SSE blocks and keeps the partial tail', () => {
  const { events, rest } = parseSse(
    'retry: 3000\nevent: ready\ndata: {"after":4}\n\n: keep-alive\n\nid: 5\nevent: change\ndata: {"id":5,"topic":"order"}\n\nid: 6\nevent: ch',
  );
  expect(events).toEqual([
    { event: 'ready', data: '{"after":4}' },
    { event: 'change', data: '{"id":5,"topic":"order"}' },
  ]);
  expect(rest).toBe('id: 6\nevent: ch');
});
