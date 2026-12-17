import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { AxiosResponse } from 'axios';
import { hl7Api } from '../api/endpoints';
import { Hl7Page } from '../features/hl7/Hl7Page';
import { useAuthStore } from '../store/authStore';
import type { Hl7MessageDetail, Hl7MessageSummary, Hl7Parsed } from '../types';

jest.mock('../api/endpoints', () => ({
  hl7Api: {
    list: jest.fn(),
    get: jest.fn(),
    stats: jest.fn(),
    retry: jest.fn(),
    replay: jest.fn(),
    dispatch: jest.fn(),
    inspect: jest.fn(),
    receive: jest.fn(),
  },
}));
const api = hl7Api as jest.Mocked<typeof hl7Api>;
const ok = <T,>(data: T) => ({ data, status: 200 }) as AxiosResponse<T>;

/** The first message row, once the list has loaded. */
async function firstRow() {
  const list = await screen.findByRole('list', { name: 'HL7 messages' });
  await within(list).findByText('ADT^A08');
  return within(list).getByRole('button');
}

const FAILED: Hl7MessageSummary = {
  message_id: 4,
  direction: 'outbound',
  message_type: 'ADT^A08',
  control_id: 'C4',
  sender: 'HCIS_EMR',
  receiver: 'HCIS_RIS_LIS',
  status: 'retrying',
  ack_code: null,
  attempts: 2,
  next_attempt_at: null,
  last_error: 'Delivery failed: connection refused',
  patient_id: 1,
  trigger: 'patient:1',
  replay_of: null,
  created_at: '2026-12-15T10:00:00Z',
  sent_at: null,
};
const DETAIL: Hl7MessageDetail = {
  ...FAILED,
  raw: 'MSH|^~\\&|HCIS_EMR|X\rPID|1||P000001',
  ack_raw: null,
  ack_parsed: null,
  parsed: {
    message_type: 'ADT^A08',
    control_id: 'C4',
    version: '2.5',
    issues: [],
    segments: [
      {
        index: 2,
        segment: 'PID',
        description: 'Patient identification',
        fields: [
          {
            position: 'PID-5',
            name: 'Patient name',
            value: 'Example^Nour',
            components: ['Example', 'Nour'],
            repetitions: 1,
          },
        ],
      },
    ],
  },
};

function renderPage(role: 'admin' | 'staff') {
  useAuthStore.setState({
    user: { user_id: 1, email: 'a@example.com', role, full_name: 'A' },
  } as never);
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <Hl7Page />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  jest.clearAllMocks();
  api.list.mockResolvedValue(ok([FAILED]));
  api.stats.mockResolvedValue(
    ok({ counts: { outbound: { retrying: 1, sent: 5 }, inbound: {} }, receiver: '127.0.0.1:2575' }),
  );
  api.get.mockResolvedValue(ok(DETAIL));
  api.retry.mockResolvedValue(ok({ ...FAILED, status: 'sent' }));
  api.replay.mockResolvedValue(ok({ ...FAILED, message_id: 9, replay_of: 4 }));
});

describe('HL7 interface page (7.49, B3.4)', () => {
  it('lists messages with counts and shows the parsed segments', async () => {
    renderPage('admin');
    const row = await firstRow();
    expect(await screen.findByText('127.0.0.1:2575')).toBeInTheDocument();
    await userEvent.click(row);
    expect(await screen.findByText('Patient name')).toBeInTheDocument();
    expect(screen.getByText(/connection refused/)).toBeInTheDocument();
  });

  it('lets an admin retry and replay a message', async () => {
    renderPage('admin');
    await userEvent.click(await firstRow());
    await userEvent.click(await screen.findByRole('button', { name: /Retry/ }));
    await waitFor(() => expect(api.retry).toHaveBeenCalledWith(4));
    await userEvent.click(screen.getByRole('button', { name: /Replay as new/ }));
    await waitFor(() => expect(api.replay).toHaveBeenCalledWith(4));
  });

  it('gives staff a read-only view', async () => {
    renderPage('staff');
    await userEvent.click(await firstRow());
    await screen.findByText('Patient name');
    expect(screen.queryByRole('button', { name: /Retry/ })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Send queued now/ })).not.toBeInTheDocument();
  });

  it('parses a pasted message in the inspector', async () => {
    api.inspect.mockResolvedValue(
      ok({
        ...(DETAIL.parsed as Hl7Parsed),
        issues: [
          {
            level: 'error',
            code: '102',
            location: 'OBX[1]-5',
            message: 'A numeric (NM) result must be a number.',
          },
        ],
      }),
    );
    renderPage('staff');
    await userEvent.click(screen.getByRole('tab', { name: 'Inspector' }));
    await userEvent.click(screen.getByRole('button', { name: 'Parse & validate' }));
    expect(await screen.findByText(/OBX\[1\]-5: A numeric/)).toBeInTheDocument();
  });
});
