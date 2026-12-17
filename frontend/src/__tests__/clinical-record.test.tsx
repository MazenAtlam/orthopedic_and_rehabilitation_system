import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import type { AxiosResponse } from 'axios';
import type React from 'react';
import { recordApi } from '../api/endpoints';
import { DiagnosisCoder } from '../features/record/DiagnosesTab';
import { OrderDetail } from '../features/ris/OrderDetail';
import { useAuthStore } from '../store/authStore';
import type { ClinicalOrder, Diagnosis } from '../types/clinical';

jest.mock('../api/endpoints', () => ({
  recordApi: {
    setCodes: jest.fn(),
    order: jest.fn(),
    radiologists: jest.fn(),
    setOrderStatus: jest.fn(),
    addResult: jest.fn(),
    saveReport: jest.fn(),
  },
}));
const api = recordApi as jest.Mocked<typeof recordApi>;
const ok = <T,>(data: T) => ({ data, status: 200 }) as AxiosResponse<T>;

function renderAs(staffType: 'doctor' | 'radiologist' | null, ui: React.ReactElement) {
  useAuthStore.setState({
    user: {
      user_id: 1,
      email: 'a@example.com',
      role: staffType ? 'staff' : 'patient',
      staff_type: staffType,
      full_name: 'A',
    },
  } as never);
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
}

const DEMO_C: Diagnosis = {
  diagnosis_id: 7,
  patient_id: 2,
  patient_name: 'Omar Example',
  encounter_id: null,
  snomed_concept: 'DEMO-C',
  term: 'Fictional disorder C',
  context: [],
  coding_status: 'proposed',
  map_advice: null,
  release: 'HCIS-DEMO 2026-12-demo',
  fictional: true,
  confirmed_at: null,
  recorded_at: '2026-12-15T10:00:00Z',
  suggestions: [
    {
      group: 1,
      target: 'TEST-4',
      advice: null,
      rule: 'TRUE',
      alternatives: [],
      needs_information: false,
    },
    {
      group: 2,
      target: 'TEST-5',
      advice: null,
      rule: 'TRUE',
      alternatives: [],
      needs_information: false,
    },
  ],
  codes: [],
};

describe('SNOMED → ICD-10 coder (SB1.8-SB1.10)', () => {
  beforeEach(() => jest.clearAllMocks());

  it('pre-fills one code per map group, labels fictional data and confirms both', async () => {
    api.setCodes.mockResolvedValue(ok({ ...DEMO_C, coding_status: 'confirmed' }));
    renderAs('doctor', <DiagnosisCoder diagnosis={DEMO_C} canConfirm />);
    expect(screen.getByText('fictional test data')).toBeInTheDocument();
    expect(screen.getByLabelText('ICD-10 code for group 1')).toHaveValue('TEST-4');
    expect(screen.getByLabelText('ICD-10 code for group 2')).toHaveValue('TEST-5');
    await userEvent.click(screen.getByRole('button', { name: 'Confirm coding' }));
    await waitFor(() =>
      expect(api.setCodes).toHaveBeenCalledWith(
        7,
        [
          { group: 1, code: 'TEST-4' },
          { group: 2, code: 'TEST-5' },
        ],
        true,
      ),
    );
  });

  it('shows the alternatives when the rule needs more information', () => {
    const pending: Diagnosis = {
      ...DEMO_C,
      snomed_concept: 'DEMO-B',
      coding_status: 'pending_coding',
      suggestions: [
        {
          group: 1,
          target: null,
          advice: 'CONTEXT NEEDED',
          rule: null,
          alternatives: ['TEST-2', 'TEST-3'],
          needs_information: true,
        },
      ],
    };
    renderAs('doctor', <DiagnosisCoder diagnosis={pending} canConfirm />);
    expect(screen.getByText(/needs more information: TEST-2 or TEST-3/)).toBeInTheDocument();
    expect(screen.getByText('pending coding')).toBeInTheDocument();
  });

  it('is read-only without the right to confirm', () => {
    renderAs(null, <DiagnosisCoder diagnosis={DEMO_C} canConfirm={false} />);
    expect(screen.queryByRole('button', { name: 'Confirm coding' })).not.toBeInTheDocument();
  });
});

const CT: ClinicalOrder = {
  order_id: 3,
  patient_id: 1,
  patient_name: 'Nour Example',
  mrn: 'MRN0000001',
  category: 'imaging',
  code: '24816-1',
  display: 'CT Knee without contrast',
  priority: 'urgent',
  status: 'completed',
  indication: 'Suspected plateau fracture',
  accession_number: 'ACC2026000001',
  modality: 'CT',
  body_part: 'KNEE',
  device: 'CT-1',
  duration_minutes: 30,
  scheduled_at: null,
  scan_id: 12,
  price: 1800,
  cancel_reason: null,
  ordered_at: '2026-12-15T08:00:00Z',
  history: [
    { from_status: null, to_status: 'requested', changed_at: '2026-12-15T08:00:00Z', note: null },
    {
      from_status: 'in_progress',
      to_status: 'completed',
      changed_at: '2026-12-15T09:00:00Z',
      note: null,
    },
  ],
  results: [],
  report: null,
};

describe('RIS order detail (4.8-4.14)', () => {
  beforeEach(() => {
    jest.clearAllMocks();
    api.radiologists.mockResolvedValue(ok([{ staff_id: 9, full_name: 'Demo Radiologist' }]));
  });

  it('lets a radiologist write and sign the structured report', async () => {
    api.order.mockResolvedValue(ok(CT));
    api.saveReport.mockResolvedValue(
      ok({
        ...CT,
        status: 'reported',
        report: {
          status: 'final',
          indication: 'Suspected plateau fracture',
          technique: 'Axial CT',
          findings: 'Depressed lateral plateau.',
          impression: 'Schatzker II.',
          author_name: 'Demo Radiologist',
          signed_by_name: 'Demo Radiologist',
          signed_at: '2026-12-15T10:00:00Z',
        },
      }),
    );
    renderAs('radiologist', <OrderDetail orderId={3} />);
    expect(await screen.findByText('ACC2026000001')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Write report' }));
    expect(screen.getByLabelText('indication')).toHaveValue('Suspected plateau fracture');
    await userEvent.type(screen.getByLabelText('findings'), 'Depressed lateral plateau.');
    await userEvent.type(screen.getByLabelText('impression'), 'Schatzker II.');
    await userEvent.click(screen.getByRole('button', { name: /Sign final report/ }));
    await waitFor(() => expect(api.saveReport).toHaveBeenCalled());
    expect(api.saveReport.mock.calls[0][1]).toMatchObject({
      findings: 'Depressed lateral plateau.',
      impression: 'Schatzker II.',
      sign: true,
    });
    expect(await screen.findByText(/Signed by Demo Radiologist/)).toBeInTheDocument();
  });

  it('offers a doctor only a preliminary draft', async () => {
    api.order.mockResolvedValue(ok(CT));
    renderAs('doctor', <OrderDetail orderId={3} />);
    await userEvent.click(await screen.findByRole('button', { name: 'Write report' }));
    expect(screen.getByRole('button', { name: 'Save preliminary' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Sign final report/ })).not.toBeInTheDocument();
  });

  it('moves a requested order through scheduling and needs a reason to cancel', async () => {
    api.order.mockResolvedValue(ok({ ...CT, status: 'requested', scan_id: null }));
    api.setOrderStatus.mockResolvedValue(ok({ ...CT, status: 'scheduled' }));
    renderAs('doctor', <OrderDetail orderId={3} />);
    const cancel = await screen.findByRole('button', { name: 'Cancel order' });
    expect(cancel).toBeDisabled();
    await screen.findByRole('option', { name: 'Demo Radiologist' });
    await userEvent.selectOptions(screen.getByLabelText('Radiologist'), '9');
    await userEvent.type(screen.getByLabelText('Device'), 'CT-1');
    await userEvent.click(screen.getByRole('button', { name: 'Mark scheduled' }));
    await waitFor(() =>
      expect(api.setOrderStatus).toHaveBeenCalledWith(
        3,
        expect.objectContaining({ status: 'scheduled', device: 'CT-1', radiologist_id: 9 }),
      ),
    );
  });

  it('shows lab results with the original unit and the flag to patients', async () => {
    api.order.mockResolvedValue(
      ok({
        ...CT,
        category: 'lab',
        code: '1988-5',
        display: 'CRP',
        accession_number: null,
        status: 'reported',
        results: [
          {
            observation_id: 1,
            loinc_code: '1988-5',
            display: 'CRP',
            value_numeric: 14,
            value_text: null,
            unit: 'mg/L',
            reference_low: 0,
            reference_high: 5,
            flag: 'H',
            status: 'final',
            source: 'Analyzer-7',
            original_value: '1.4',
            original_unit: 'mg/dL',
            observed_at: '2026-12-15T09:00:00Z',
          },
        ],
      }),
    );
    renderAs(null, <OrderDetail orderId={3} />);
    expect(await screen.findByText('High')).toBeInTheDocument();
    expect(screen.getByText('entered 1.4 mg/dL')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Record result/ })).not.toBeInTheDocument();
  });
});
