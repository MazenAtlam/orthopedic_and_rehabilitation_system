import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { AxiosResponse } from 'axios';
import { imagingApi } from '../api/endpoints';
import { ImageLab } from '../features/imaging/lab/ImageLab';
import type { VolumeMeta } from '../features/imaging/lab/imageMath';
import type { Scan } from '../types';

jest.mock('../api/endpoints', () => ({
  imagingApi: {
    getSeries: jest.fn(),
    getVolume: jest.fn(),
    getQc: jest.fn(),
    listAnnotations: jest.fn(),
    saveAnnotation: jest.fn(),
    deleteAnnotation: jest.fn(),
    updateAnnotation: jest.fn(),
  },
}));
const api = imagingApi as jest.Mocked<typeof imagingApi>;
const ok = <T,>(data: T) => ({ data, status: 200 }) as AxiosResponse<T>;

const META: VolumeMeta = {
  dimensions: { slices: 4, rows: 8, columns: 8 },
  spacing_mm: { slice: 2, row: 0.5, column: 0.5 },
  modality: 'CT',
  is_volume: true,
  encoding: { dtype: 'int16', scale: 1, offset: 0 },
  display: {
    window_center: 300,
    window_width: 2000,
    value_min: -1000,
    value_max: 1200,
    units: 'HU',
    spacing_known: true,
  },
  study: { study_uid: '1.2.3', series_count: 1 },
  series: [{ series_uid: '1.2.3.4', modality: 'CT', instance_count: 4, shown: true }],
  instances: [],
  patient: { patient_id: 'DEMO-1', sex: 'O' },
};
const SCAN: Scan = {
  scan_id: 7,
  patient_id: 1,
  study_uid: '1.2.3',
  modality: 'CT',
  body_part: 'KNEE',
  study_date: '2026-12-01',
  uploaded_at: '2026-12-01T10:00:00Z',
} as Scan;

function renderLab(canAnnotate = true) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <ImageLab scan={SCAN} canAnnotate={canAnnotate} />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  jest.clearAllMocks();
  api.getSeries.mockResolvedValue(ok(META));
  api.getVolume.mockResolvedValue(ok(new Int16Array(4 * 8 * 8).fill(40).buffer));
  api.listAnnotations.mockResolvedValue(ok([]));
  api.getQc.mockResolvedValue(
    ok({
      status: 'warn',
      checked_instances: 4,
      issues: [
        {
          level: 'warning',
          code: 'missing_slices',
          message: 'Instance numbers [3] are missing from the series.',
        },
      ],
    }),
  );
});

describe('Image lab (S1.29-S1.42, M1-M3)', () => {
  it('offers 2D, MPR, filter comparison, 3D and DICOM info for a volume', async () => {
    renderLab();
    expect(await screen.findByTestId('image-lab')).toBeInTheDocument();
    for (const name of ['2D', 'MPR', 'Compare filters', '3D', 'DICOM info & QC']) {
      expect(screen.getByRole('button', { name: new RegExp(name) })).toBeInTheDocument();
    }
    expect(screen.getByRole('toolbar', { name: 'Measurement tools' })).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: /MPR/ }));
    expect(screen.getAllByTestId('slice-canvas')).toHaveLength(3);
    await userEvent.click(screen.getByRole('button', { name: /Compare filters/ }));
    expect(screen.getAllByTestId('slice-canvas')).toHaveLength(2);
    expect(screen.getByText(/always use the original/)).toBeInTheDocument();
  });

  it('shows the DICOM hierarchy and the QC report', async () => {
    renderLab();
    await userEvent.click(await screen.findByRole('button', { name: /DICOM info & QC/ }));
    const tree = screen.getByRole('region', { name: 'DICOM hierarchy' });
    expect(within(tree).getByText(/Study 1.2.3/)).toBeInTheDocument();
    expect(screen.getByText('0.50 × 0.50 × 2.00')).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText(/WARNING: Instance numbers/)).toBeInTheDocument());
  });

  it('hides drawing tools and QC from read-only viewers', async () => {
    renderLab(false);
    await screen.findByTestId('image-lab');
    expect(screen.queryByRole('toolbar', { name: 'Measurement tools' })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: /DICOM info & QC/ }));
    expect(screen.queryByRole('region', { name: 'DICOM quality control' })).not.toBeInTheDocument();
    expect(api.getQc).not.toHaveBeenCalled();
  });
});
