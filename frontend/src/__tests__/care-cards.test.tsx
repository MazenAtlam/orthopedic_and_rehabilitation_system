import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { AxiosResponse } from 'axios';
import type React from 'react';
import { recordApi } from '../api/endpoints';
import { AccessLogPage } from '../features/record/AccessLogPage';
import { BundleImportCard, CoverageCard, RemindersCard } from '../features/record/CareCards';

jest.mock('../api/endpoints', () => ({
  recordApi: {
    reminders: jest.fn(),
    coverages: jest.fn(),
    addCoverage: jest.fn(),
    setCoverageActive: jest.fn(),
    importBundle: jest.fn(),
    accessLog: jest.fn(),
  },
}));
const api = recordApi as jest.Mocked<typeof recordApi>;
const ok = <T,>(data: T) => ({ data, status: 200 }) as AxiosResponse<T>;

function renderWithQuery(ui: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
}

beforeEach(() => jest.clearAllMocks());

it('lists clinical reminders by level (3.10)', async () => {
  api.reminders.mockResolvedValue(
    ok([
      { kind: 'pain', level: 'alert', message: 'Latest pain score is 8/10.' },
      { kind: 'follow_up', level: 'info', message: 'No follow-up appointment is booked.' },
    ]),
  );
  renderWithQuery(<RemindersCard patientId={1} />);
  expect(await screen.findByText('Latest pain score is 8/10.')).toBeInTheDocument();
  expect(screen.getByText('No follow-up appointment is booked.')).toBeInTheDocument();
});

it('adds an insurance policy with its coverage percent (2.14)', async () => {
  api.coverages.mockResolvedValue(ok([]));
  api.addCoverage.mockResolvedValue(ok({} as never));
  renderWithQuery(<CoverageCard patientId={4} canEdit />);
  expect(await screen.findByText(/Self-pay/)).toBeInTheDocument();
  await userEvent.type(screen.getByLabelText('Payer'), 'Demo Health');
  await userEvent.type(screen.getByLabelText('Member ID'), 'DHI-1');
  await userEvent.clear(screen.getByLabelText('Coverage percent'));
  await userEvent.type(screen.getByLabelText('Coverage percent'), '75');
  await userEvent.click(screen.getByRole('button', { name: 'Add policy' }));
  await waitFor(() =>
    expect(api.addCoverage).toHaveBeenCalledWith(
      4,
      expect.objectContaining({
        payer_name: 'Demo Health',
        member_id: 'DHI-1',
        coverage_percent: 75,
      }),
    ),
  );
});

it('hides policy editing from patients', async () => {
  api.coverages.mockResolvedValue(
    ok([
      {
        coverage_id: 1,
        patient_id: 4,
        payer_name: 'Demo Health',
        member_id: 'DHI-1',
        plan_name: null,
        coverage_percent: 80,
        valid_from: '2026-01-01',
        valid_to: null,
        active: true,
      },
    ]),
  );
  renderWithQuery(<CoverageCard patientId={4} canEdit={false} />);
  expect(await screen.findByText('80% covered')).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'Add policy' })).not.toBeInTheDocument();
});

it('rejects invalid JSON before calling the FHIR import (2.18)', async () => {
  renderWithQuery(<BundleImportCard patientId={1} />);
  await userEvent.type(screen.getByLabelText('FHIR Bundle JSON'), 'not json');
  await userEvent.click(screen.getByRole('button', { name: /Import/ }));
  expect(await screen.findByRole('alert')).toBeInTheDocument();
  expect(api.importBundle).not.toHaveBeenCalled();
});

it('shows and filters the access log (3.20)', async () => {
  api.accessLog.mockResolvedValue(
    ok({
      total: 1,
      page: 1,
      items: [
        {
          log_id: 1,
          user_id: 2,
          email: 'doctor1@hcis.test',
          action: 'report.sign',
          resource: 'order/3',
          ip_address: '127.0.0.1',
          created_at: '2026-12-15T10:00:00Z',
        },
      ],
    }),
  );
  renderWithQuery(<AccessLogPage />);
  expect(await screen.findByText('report.sign')).toBeInTheDocument();
  await userEvent.type(screen.getByLabelText('Action starts with'), 'r');
  await waitFor(() =>
    expect(api.accessLog).toHaveBeenLastCalledWith(
      expect.objectContaining({ action: 'r', page: 1 }),
    ),
  );
});
