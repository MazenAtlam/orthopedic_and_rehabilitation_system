import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import type { AxiosResponse } from 'axios';
import { authApi, fhirApi, imagingApi } from '../api/endpoints';
import { AppShell } from '../components/layout/AppShell';
import { computePixelBoxes } from '../features/dicom-cdss/detectionGeometry';
import { DicomViewerPage } from '../features/dicom-cdss/DicomViewerPage';
import { useAuthStore } from '../store/authStore';
import { useDicomToolStore } from '../store/dicomToolStore';
import type { CdssResult, Detection } from '../types';

jest.mock('../api/endpoints', () => ({
  authApi: {
    logout: jest.fn(),
  },
  fhirApi: {
    searchResource: jest.fn(),
  },
  imagingApi: {
    getCdssResult: jest.fn(),
    analyzeScan: jest.fn(),
    reviewCdssResult: jest.fn(),
    fetchCdssImageBlob: jest.fn(),
  },
}));

const mockedAuth = authApi as jest.Mocked<typeof authApi>;
const mockedFhir = fhirApi as jest.Mocked<typeof fhirApi>;
const mockedImaging = imagingApi as jest.Mocked<typeof imagingApi>;

function ok<T>(data: T): AxiosResponse<T> {
  return {
    data,
    status: 200,
    statusText: 'OK',
    headers: {},
    config: {} as AxiosResponse['config'],
  };
}

describe('AppShell navigation & DicomViewerPage workstation', () => {
  beforeEach(() => {
    jest.clearAllMocks();
    useDicomToolStore.getState().resetView();
  });

  it('filters sidebar links by role, hides role-switcher, and calls authApi.logout on Sign Out', async () => {
    useAuthStore.getState().login(
      {
        user_id: 4,
        email: 'patient1@hcis.test',
        role: 'patient',
        is_active: true,
        full_name: 'Omar Hassan',
        patient_id: 1,
      },
      'patient-jwt',
    );
    mockedAuth.logout.mockResolvedValueOnce(ok({ message: 'Logged out.' }));

    render(
      <MemoryRouter initialEntries={['/dashboard']}>
        <Routes>
          <Route path="/login" element={<div>Signed Out Screen</div>} />
          <Route element={<AppShell />}>
            <Route path="/dashboard" element={<div>Patient Overview</div>} />
          </Route>
        </Routes>
      </MemoryRouter>,
    );

    expect(screen.getByText('OrthoRehab')).toBeInTheDocument();
    expect(screen.queryByLabelText(/Switch Role/i)).not.toBeInTheDocument();
    // Patient sees Appointments & Billing, but NOT Admin User Management
    expect(screen.getByText('Appointments')).toBeInTheDocument();
    expect(screen.getByText('Billing & ICD-10')).toBeInTheDocument();
    expect(screen.queryByText('User Management')).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: /Sign Out/i }));
    await waitFor(() => {
      expect(mockedAuth.logout).toHaveBeenCalled();
      expect(screen.getByText('Signed Out Screen')).toBeInTheDocument();
    });
    expect(useAuthStore.getState().isAuthenticated).toBe(false);
  });

  it('renders DicomViewerPage with FHIR ImagingStudy metadata and switches viewport layouts', async () => {
    useAuthStore.getState().login(
      {
        user_id: 2,
        email: 'doctor1@hcis.test',
        role: 'staff',
        is_active: true,
        full_name: 'Dr. Karim Nabil',
        staff_type: 'doctor',
        staff_id: 1,
      },
      'staff-jwt',
    );

    mockedFhir.searchResource.mockImplementation((resourceType: string) => {
      if (resourceType === 'ImagingStudy') {
        return Promise.resolve(
          ok({
            resourceType: 'Bundle',
            type: 'searchset',
            total: 1,
            entry: [
              {
                resource: {
                  resourceType: 'ImagingStudy',
                  id: '42',
                  subject: { reference: 'Patient/1' },
                  identifier: [{ system: 'urn:dicom:uid', value: 'urn:oid:2.25.999' }],
                },
              },
            ],
          }),
        );
      }
      return Promise.resolve(
        ok({
          resourceType: 'Bundle',
          type: 'searchset',
          total: 1,
          entry: [
            {
              resource: {
                resourceType: 'DiagnosticReport',
                id: '11',
                status: 'final',
                conclusion: 'Medial joint space narrowing consistent with OA.',
              },
            },
          ],
        }),
      );
    });

    mockedImaging.getCdssResult.mockRejectedValueOnce(new Error('No CDSS result yet'));
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <DicomViewerPage />
      </QueryClientProvider>,
    );

    expect(
      await screen.findByText(/Medial joint space narrowing consistent with OA\./i),
    ).toBeInTheDocument();
    expect(screen.getByText('Study #42')).toBeInTheDocument();

    // Switch to MPR (3 planes: AXIAL, SAGITTAL, CORONAL) and 3D Vol
    await userEvent.click(screen.getByRole('button', { name: /MPR/i }));
    expect(screen.getByText(/SAGITTAL/)).toBeInTheDocument();
    expect(screen.getByText(/CORONAL/)).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: /3D Vol/i }));
    expect(screen.getByText('3D Orthopedic Reconstruction')).toBeInTheDocument();
  });

  it('computes normalized detection pixel coordinates accurately across display sizes', () => {
    const detections: Detection[] = [
      { label: 'fracture', confidence: 0.87, x: 0.41, y: 0.52, w: 0.12, h: 0.09 },
      { label: 'fracture', confidence: 0.55, x: 0.6, y: 0.3, w: 0.08, h: 0.07 },
    ];

    const small = computePixelBoxes(detections, 400, 300);
    expect(small[0]).toEqual({
      label: 'fracture 87%',
      x: 0.41 * 400,
      y: 0.52 * 300,
      w: 0.12 * 400,
      h: 0.09 * 300,
    });
    expect(small[1]).toEqual({
      label: 'fracture 55%',
      x: 0.6 * 400,
      y: 0.3 * 300,
      w: 0.08 * 400,
      h: 0.07 * 300,
    });

    const large = computePixelBoxes(detections, 1000, 800);
    expect(large[0].x).toBeCloseTo(410);
    expect(large[0].y).toBeCloseTo(416);
    expect(large[0].w).toBeCloseTo(120);
    expect(large[0].h).toBeCloseTo(72);
    expect(computePixelBoxes([], 1000, 800)).toEqual([]);
  });

  it('renders pending detections for staff and submits whole-result Accept / Reject', async () => {
    useAuthStore.getState().login(
      {
        user_id: 2,
        email: 'doctor1@hcis.test',
        role: 'staff',
        is_active: true,
        full_name: 'Dr. Karim Nabil',
        staff_type: 'doctor',
        staff_id: 1,
      },
      'staff-jwt',
    );

    mockedFhir.searchResource.mockImplementation((resourceType: string) => {
      if (resourceType === 'ImagingStudy') {
        return Promise.resolve(
          ok({
            resourceType: 'Bundle',
            type: 'searchset',
            total: 1,
            entry: [{ resource: { resourceType: 'ImagingStudy', id: '12' } }],
          }),
        );
      }
      return Promise.resolve(
        ok({ resourceType: 'Bundle', type: 'searchset', total: 0, entry: [] }),
      );
    });

    const pendingResult: CdssResult = {
      result_id: 77,
      scan_id: 12,
      model_version: 'ortho-det-v1.0',
      finding: 'Possible fracture (2 regions)',
      confidence: 0.87,
      detections: [
        { label: 'fracture', confidence: 0.87, x: 0.41, y: 0.52, w: 0.12, h: 0.09 },
        { label: 'fracture', confidence: 0.55, x: 0.6, y: 0.3, w: 0.08, h: 0.07 },
      ],
      image_width: 640,
      image_height: 640,
      report_text: 'AI-assisted result, requires clinician review.',
      review_status: 'pending',
      reviewed_by: null,
      created_at: '2026-11-20T10:00:00Z',
    };

    mockedImaging.getCdssResult.mockResolvedValue(ok(pendingResult));
    mockedImaging.fetchCdssImageBlob.mockRejectedValue(new Error('offline preview'));
    mockedImaging.reviewCdssResult.mockResolvedValueOnce(
      ok({ ...pendingResult, review_status: 'accepted', reviewed_by: 1 }),
    );

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <DicomViewerPage />
      </QueryClientProvider>,
    );

    expect(await screen.findByText('Possible fracture (2 regions)')).toBeInTheDocument();
    expect(screen.getByTestId('cdss-confidence-badge')).toHaveTextContent('87%');
    expect(screen.getByTestId('cdss-overlay-canvas')).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: /^Accept$/i }));
    await waitFor(() => {
      expect(mockedImaging.reviewCdssResult).toHaveBeenCalledWith(77, 'accepted');
    });
  });

  it('omits percentage when confidence is null and hides review buttons from patients', async () => {
    useAuthStore.getState().login(
      {
        user_id: 4,
        email: 'patient1@hcis.test',
        role: 'patient',
        is_active: true,
        full_name: 'Omar Hassan',
        patient_id: 1,
      },
      'patient-jwt',
    );

    mockedFhir.searchResource.mockImplementation((resourceType: string) => {
      if (resourceType === 'ImagingStudy') {
        return Promise.resolve(
          ok({
            resourceType: 'Bundle',
            type: 'searchset',
            total: 1,
            entry: [{ resource: { resourceType: 'ImagingStudy', id: '12' } }],
          }),
        );
      }
      return Promise.resolve(
        ok({ resourceType: 'Bundle', type: 'searchset', total: 0, entry: [] }),
      );
    });

    const normalAccepted: CdssResult = {
      result_id: 78,
      scan_id: 12,
      model_version: 'ortho-det-v1.0',
      finding: 'No fracture detected',
      confidence: null,
      detections: [],
      image_width: 640,
      image_height: 640,
      report_text: 'No fracture detected by AI. This does not exclude a fracture.',
      review_status: 'accepted',
      reviewed_by: 1,
      created_at: '2026-11-20T10:05:00Z',
    };

    mockedImaging.getCdssResult.mockResolvedValue(ok(normalAccepted));
    mockedImaging.fetchCdssImageBlob.mockRejectedValue(new Error('offline preview'));

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <DicomViewerPage />
      </QueryClientProvider>,
    );

    expect(await screen.findByText('No fracture detected')).toBeInTheDocument();
    expect(
      screen.getByText('No fracture detected by AI. This does not exclude a fracture.'),
    ).toBeInTheDocument();
    expect(screen.queryByTestId('cdss-confidence-badge')).not.toBeInTheDocument();
    expect(screen.queryByText(/0%|100%/)).not.toBeInTheDocument();
    expect(screen.queryByTestId('cdss-review-actions')).not.toBeInTheDocument();
    expect(
      screen.queryByRole('button', { name: /Run AI Fracture Analysis/i }),
    ).not.toBeInTheDocument();
  });
});
