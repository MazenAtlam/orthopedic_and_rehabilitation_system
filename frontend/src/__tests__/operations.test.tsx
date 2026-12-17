import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { AxiosResponse } from 'axios';
import type React from 'react';
import { operationsApi } from '../api/endpoints';
import { OperationsPage } from '../features/operations/OperationsPage';
import { useA11yStore } from '../store/a11yStore';

jest.mock('../api/endpoints', () => ({
  operationsApi: {
    waitingList: jest.fn(),
    simulate: jest.fn(),
    modelEvaluation: jest.fn(),
    storageConsistency: jest.fn(),
  },
}));
const api = operationsApi as jest.Mocked<typeof operationsApi>;
const ok = <T,>(data: T) => ({ data, status: 200 }) as AxiosResponse<T>;

function renderWithQuery(ui: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
}

const evaluation = {
  model_version: 'ortho-det-v1.0',
  threshold: 0.035,
  dataset: 'FracAtlas',
  val: { sensitivity: 0.86, specificity: 0.67 },
  test: {
    n_images: 291,
    n_fractured: 63,
    n_normal: 228,
    box_precision: 0.12,
    box_recall: 0.59,
    map50_ultralytics: 0.375,
    image_sensitivity: 0.905,
    image_sensitivity_wilson95: [0.81, 0.96] as [number, number],
    image_specificity: 0.588,
    image_specificity_wilson95: [0.52, 0.65] as [number, number],
    image_confusion: { tp: 57, fp: 94, tn: 134, fn: 6 },
    per_region: {},
  },
};

it('ranks the waiting list, runs a scenario and shows model metrics', async () => {
  api.waitingList.mockResolvedValue(
    ok([
      {
        rank: 1,
        order_id: 5,
        patient_id: 1,
        patient_name: 'Amal Hassan',
        mrn: 'MRN0000001',
        category: 'imaging',
        display: 'XR knee',
        priority: 'stat' as const,
        waited_days: 2,
        target_days: 1,
        overdue: true,
        pain: 8,
        score: 128,
        reasons: ['stat priority (+100)', 'pain 8/10 (+24)'],
      },
    ]),
  );
  api.modelEvaluation.mockResolvedValue(ok(evaluation));
  api.simulate.mockResolvedValue(
    ok({
      capacity_per_day: 32,
      effective_capacity_per_day: 28.8,
      final_backlog: 0,
      mean_wait_days: 1.2,
      mean_utilisation: 0.9,
      days_to_clear_backlog: 5,
      stable: true,
      timeline: [{ day: 1, queue: 10, served: 28.8, utilisation: 1 }],
    }),
  );
  renderWithQuery(<OperationsPage />);
  expect(await screen.findByText('Amal Hassan')).toBeInTheDocument();
  expect(screen.getByText('stat priority (+100) · pain 8/10 (+24)')).toBeInTheDocument();
  expect(await screen.findByText('90.5%')).toBeInTheDocument();
  await userEvent.click(screen.getByRole('button', { name: 'Run scenario' }));
  expect(await screen.findByText('Stable')).toBeInTheDocument();
  expect(screen.getByText('backlog cleared in 5 days')).toBeInTheDocument();
});

it('accessibility mode toggles classes on the page root', () => {
  useA11yStore.getState().toggleLargeText();
  expect(document.documentElement.classList.contains('a11y-large')).toBe(true);
  useA11yStore.getState().toggleHighContrast();
  expect(document.documentElement.classList.contains('a11y-contrast')).toBe(true);
  useA11yStore.getState().toggleLargeText();
  expect(document.documentElement.classList.contains('a11y-large')).toBe(false);
});
