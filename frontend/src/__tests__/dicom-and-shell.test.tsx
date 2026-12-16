import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { AxiosError, type AxiosResponse } from 'axios';
import { authApi, imagingApi } from '../api/endpoints';
import { AppShell } from '../components/layout/AppShell';
import { PatientImagingPanel } from '../features/imaging/PatientImagingPanel';
import { useAuthStore } from '../store/authStore';
import type { CdssResult, Scan, User } from '../types';

jest.mock('../api/endpoints', () => ({
  authApi: {
    logout: jest.fn(),
  },
  clinicalApi: {
    getPatientRecords: jest.fn().mockResolvedValue({ data: [] }),
  },
  imagingApi: {
    removeScan: jest.fn(),
    uploadScan: jest.fn(),
    listScans: jest.fn(),
    getViewerToken: jest.fn(),
    analyzeScan: jest.fn(),
    getCdssResult: jest.fn(),
    reviewCdssResult: jest.fn(),
    fetchCdssImageBlob: jest.fn(),
    listAnnotations: jest.fn(),
    saveAnnotation: jest.fn(),
    listKeyImages: jest.fn(),
    keyImageBlob: jest.fn(),
    deleteKeyImage: jest.fn(),
  },
}));

const mockedAuth = authApi as jest.Mocked<typeof authApi>;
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

function notFound(): AxiosError {
  const response = {
    data: { error: { code: 'not_found', message: 'No result.' } },
    status: 404,
    statusText: 'Not Found',
    headers: {},
    config: {} as AxiosResponse['config'],
  } as AxiosResponse;
  return new AxiosError('Not Found', 'ERR_BAD_REQUEST', undefined, undefined, response);
}

const STAFF: User = {
  user_id: 2,
  email: 'doctor1@hcis.test',
  role: 'staff',
  is_active: true,
  full_name: 'Dr. Karim Nabil',
  staff_type: 'doctor',
  staff_id: 1,
};

const PATIENT: User = {
  user_id: 4,
  email: 'patient1@hcis.test',
  role: 'patient',
  is_active: true,
  full_name: 'Omar Hassan',
  patient_id: 1,
};

const SCANS: Scan[] = [
  {
    scan_id: 7,
    patient_id: 1,
    study_uid: '1.2.840.1',
    orthanc_id: 'abc',
    modality: 'CR',
    body_part: 'KNEE',
    study_date: '2026-10-01',
    uploaded_by: 1,
    uploaded_at: '2026-10-01T09:00:00Z',
  },
  {
    scan_id: 9,
    patient_id: 1,
    study_uid: '1.2.840.2',
    orthanc_id: 'def',
    modality: 'MR',
    body_part: 'KNEE',
    study_date: '2026-12-01',
    uploaded_by: 1,
    uploaded_at: '2026-12-01T09:00:00Z',
  },
];

// Same shape as docs/cdss-contract/fixtures/03_pending_boxes_staff.json.
const PENDING: CdssResult = {
  result_id: 31,
  scan_id: 9,
  model_version: 'ortho-det-v1.0',
  finding: 'Possible fracture (2 regions)',
  confidence: 0.87,
  detections: [
    { label: 'fracture', confidence: 0.87, x: 0.41, y: 0.52, w: 0.12, h: 0.09 },
    { label: 'fracture', confidence: 0.55, x: 0.6, y: 0.3, w: 0.08, h: 0.07 },
  ],
  image_width: 1600,
  image_height: 1200,
  report_text: 'AI-assisted result, requires clinician review. Possible fracture in 2 regions.',
  review_status: 'pending',
  reviewed_by: null,
  created_at: '2026-12-01T10:00:00Z',
  overlay_url: '/api/v1/cdss-results/31/overlay',
};

// docs/cdss-contract/fixtures/09_accepted_no_boxes_patient.json
const ACCEPTED_NO_BOXES: CdssResult = {
  ...PENDING,
  result_id: 32,
  finding: 'No fracture detected',
  confidence: null,
  detections: [],
  report_text:
    'AI-assisted result, requires clinician review. ' +
    'No fracture detected by AI. This does not exclude a fracture.',
  review_status: 'accepted',
  reviewed_by: 4,
  overlay_url: '/api/v1/cdss-results/32/overlay',
};

function conflict(): AxiosError {
  const response = {
    data: { error: { code: 'conflict', message: 'This result has already been reviewed.' } },
    status: 409,
    statusText: 'Conflict',
    headers: {},
    config: {} as AxiosResponse['config'],
  } as AxiosResponse;
  return new AxiosError('Conflict', '409', undefined, undefined, response);
}

function renderPanel() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <PatientImagingPanel patientId={1} />
    </QueryClientProvider>,
  );
}

function mockStudies(result: CdssResult | null) {
  mockedImaging.listScans.mockResolvedValue(ok(SCANS));
  mockedImaging.getViewerToken.mockImplementation((scanId: number) =>
    Promise.resolve(
      ok({ viewer_token: `tok-${scanId}`, ohif_url: `/ohif/viewer?scan=${scanId}&token=t` }),
    ),
  );
  mockedImaging.listAnnotations.mockResolvedValue(ok([]));
  mockedImaging.listKeyImages.mockResolvedValue(ok([]));
  mockedImaging.fetchCdssImageBlob.mockRejectedValue(notFound());
  if (result) mockedImaging.getCdssResult.mockResolvedValue(ok(result));
  else mockedImaging.getCdssResult.mockRejectedValue(notFound());
}

describe('AppShell navigation', () => {
  beforeEach(() => jest.clearAllMocks());

  it('filters sidebar links by role and calls authApi.logout on Sign Out', async () => {
    useAuthStore.getState().login(PATIENT, 'patient-jwt');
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
    expect(screen.getByText('Appointments')).toBeInTheDocument();
    expect(screen.getByText('Billing & ICD-10')).toBeInTheDocument();
    expect(screen.getByText('My Profile')).toBeInTheDocument();
    expect(screen.queryByText('User Management')).not.toBeInTheDocument();
    expect(screen.queryByText('Patients')).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: /Sign Out/i }));
    await waitFor(() => {
      expect(mockedAuth.logout).toHaveBeenCalled();
      expect(screen.getByText('Signed Out Screen')).toBeInTheDocument();
    });
    expect(useAuthStore.getState().isAuthenticated).toBe(false);
  });
});

describe('PatientImagingPanel (F21 viewer, F24 CDSS, B2 notes, B3 compare)', () => {
  beforeEach(() => jest.clearAllMocks());

  it('lets staff open the newest study in OHIF and accept a pending AI result', async () => {
    useAuthStore.getState().login(STAFF, 'staff-jwt');
    mockStudies(PENDING);
    mockedImaging.reviewCdssResult.mockResolvedValueOnce(
      ok({ ...PENDING, review_status: 'accepted', reviewed_by: 1 }),
    );

    renderPanel();

    const frame = await screen.findByTitle(/DICOM viewer: MR • KNEE/);
    expect(frame).toHaveAttribute('src', '/ohif/viewer?scan=9&token=t');
    expect(await screen.findByText('Possible fracture (2 regions)')).toBeInTheDocument();
    // F24: the AI boxes are drawn over the image, with the disclaimer.
    expect(screen.getByTestId('cdss-overlay-canvas')).toBeInTheDocument();
    expect(screen.getByText('Fracture boxes (2)')).toBeInTheDocument();
    expect(screen.getByTestId('cdss-disclaimer')).toHaveTextContent(
      'AI-assisted result, requires clinician review.',
    );
    // The study-level fracture probability is shown as a percentage bar.
    expect(screen.getByTestId('cdss-probability')).toHaveTextContent('Fracture probability87%');
    expect(screen.getByText('2 regions marked on the image')).toBeInTheDocument();
    // C3: image and finding sit in one row.
    expect(screen.getByTestId('cdss-finding-column')).toHaveTextContent('Possible fracture');

    await userEvent.click(screen.getByRole('button', { name: 'Accept' }));
    await waitFor(() =>
      expect(mockedImaging.reviewCdssResult).toHaveBeenCalledWith(31, 'accepted'),
    );
    expect(await screen.findByText('accepted')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Accept' })).not.toBeInTheDocument();
  });

  it('lets staff run AI analysis when no result exists', async () => {
    useAuthStore.getState().login(STAFF, 'staff-jwt');
    mockStudies(null);
    mockedImaging.analyzeScan.mockResolvedValueOnce(ok(PENDING));

    renderPanel();
    expect(await screen.findByText(/No analysis has been run/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: /Run Analysis/i }));
    await waitFor(() => expect(mockedImaging.analyzeScan).toHaveBeenCalledWith(9));
    expect(await screen.findByRole('button', { name: 'Reject' })).toBeInTheDocument();
  });

  it('never shows unreviewed AI output or review/upload controls to a patient', async () => {
    useAuthStore.getState().login(PATIENT, 'patient-jwt');
    mockStudies(PENDING);

    renderPanel();
    expect(await screen.findByText(/No clinician-reviewed result/)).toBeInTheDocument();
    expect(screen.queryByText('Possible fracture (2 regions)')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Accept' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Run Analysis/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Upload DICOM/i })).not.toBeInTheDocument();
    expect(
      screen.queryByRole('button', { name: /Save to Patient Record/i }),
    ).not.toBeInTheDocument();
  });

  it('shows an accepted no-fracture result to the patient without any percentage', async () => {
    useAuthStore.getState().login(PATIENT, 'patient-jwt');
    mockStudies(ACCEPTED_NO_BOXES);

    renderPanel();
    expect(await screen.findByText('No fracture detected')).toBeInTheDocument();
    expect(screen.queryByRole('meter', { name: 'Model confidence' })).not.toBeInTheDocument();
    expect(screen.queryByText(/%/)).not.toBeInTheDocument();
    expect(screen.getByText(/does not exclude a fracture/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Accept' })).not.toBeInTheDocument();
  });

  it('refreshes the result after a 409 when someone else reviewed first', async () => {
    useAuthStore.getState().login(STAFF, 'staff-jwt');
    mockStudies(PENDING);
    mockedImaging.reviewCdssResult.mockRejectedValueOnce(conflict());

    renderPanel();
    await screen.findByText('Possible fracture (2 regions)');
    mockedImaging.getCdssResult.mockResolvedValue(
      ok({ ...PENDING, review_status: 'rejected', reviewed_by: 5 }),
    );
    await userEvent.click(screen.getByRole('button', { name: 'Accept' }));

    expect(await screen.findByText('This result has already been reviewed.')).toBeInTheDocument();
    expect(await screen.findByText('rejected')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Accept' })).not.toBeInTheDocument();
  });

  it('lets a doctor remove a study after confirming (C6); patients see no remove button', async () => {
    useAuthStore.getState().login(STAFF, 'staff-jwt');
    mockStudies(PENDING);
    mockedImaging.removeScan.mockResolvedValueOnce(ok(undefined as never));

    const { unmount } = renderPanel();
    await screen.findByTitle(/DICOM viewer: MR • KNEE/);
    const list = screen.getByRole('complementary', { name: 'Imaging studies' });
    const removeButtons = within(list).getAllByRole('button', { name: /Remove study #/ });
    expect(removeButtons).toHaveLength(SCANS.length);
    await userEvent.click(removeButtons[0]);
    const dialog = screen.getByRole('alertdialog');
    expect(mockedImaging.removeScan).not.toHaveBeenCalled();
    await userEvent.click(within(dialog).getByRole('button', { name: 'Remove' }));
    await waitFor(() => expect(mockedImaging.removeScan).toHaveBeenCalledTimes(1));
    unmount();

    useAuthStore.getState().login(PATIENT, 'patient-jwt');
    mockStudies(PENDING);
    renderPanel();
    await screen.findByTitle(/DICOM viewer: MR • KNEE/);
    expect(screen.queryByRole('button', { name: /Remove study #/ })).not.toBeInTheDocument();
  });

  it('shows two viewers side by side in comparison mode', async () => {
    useAuthStore.getState().login(STAFF, 'staff-jwt');
    mockStudies(PENDING);

    renderPanel();
    await screen.findByTitle(/DICOM viewer: MR • KNEE/);
    await userEvent.click(screen.getByRole('button', { name: /Compare Studies/i }));

    expect(await screen.findByTitle(/DICOM viewer: CR • KNEE/)).toHaveAttribute(
      'src',
      '/ohif/viewer?scan=7&token=t',
    );
    expect(screen.getAllByTitle(/DICOM viewer:/)).toHaveLength(2);
    const list = screen.getByRole('complementary', { name: 'Imaging studies' });
    expect(within(list).getByText(/Comparison/)).toBeInTheDocument();
  });

  it('saves a length measurement to the patient record', async () => {
    useAuthStore.getState().login(STAFF, 'staff-jwt');
    mockStudies(PENDING);
    mockedImaging.saveAnnotation.mockResolvedValueOnce(
      ok({
        annotation_id: 1,
        scan_id: 9,
        created_by: 1,
        type: 'length',
        data: { value: 12.5, unit: 'mm' },
        note: 'Patellar tendon',
        created_at: '2026-12-01T11:00:00Z',
      }),
    );

    renderPanel();
    await userEvent.selectOptions(await screen.findByLabelText('Type'), 'length');
    await userEvent.click(screen.getByRole('button', { name: /Save to Patient Record/i }));
    expect(await screen.findByText('Enter a positive length.')).toBeInTheDocument();

    await userEvent.type(screen.getByLabelText(/Value \(mm\)/), '12.5');
    await userEvent.type(screen.getByLabelText('Note'), 'Patellar tendon');
    await userEvent.click(screen.getByRole('button', { name: /Save to Patient Record/i }));

    await waitFor(() =>
      expect(mockedImaging.saveAnnotation).toHaveBeenCalledWith(9, {
        type: 'length',
        data: { source: 'web', value: 12.5, unit: 'mm' },
        note: 'Patellar tendon',
      }),
    );
  });

  it('uploads every selected slice of a series in one request', async () => {
    useAuthStore.getState().login(STAFF, 'staff-jwt');
    mockStudies(PENDING);
    mockedImaging.uploadScan.mockResolvedValueOnce(ok({ ...SCANS[1], scan_id: 12 }));

    renderPanel();
    await userEvent.click(await screen.findByRole('button', { name: /Upload DICOM/i }));
    const slices = [1, 2, 3].map(
      (n) => new File([new Uint8Array([n])], `slice${n}.dcm`, { type: 'application/dicom' }),
    );
    await userEvent.upload(screen.getByLabelText(/DICOM files/i), slices);
    expect(screen.getByText('3 files selected')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: /Upload to PACS/i }));

    await waitFor(() => expect(mockedImaging.uploadScan).toHaveBeenCalledTimes(1));
    const form = mockedImaging.uploadScan.mock.calls[0][0] as FormData;
    expect(form.getAll('file')).toHaveLength(3);
    expect(form.get('patient_id')).toBe('1');
  });
});
