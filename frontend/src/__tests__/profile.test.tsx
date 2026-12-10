import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import type { AxiosResponse } from 'axios';
import { profileApi } from '../api/endpoints';
import { ProfilePage } from '../features/profile/ProfilePage';
import { useAuthStore } from '../store/authStore';
import type { ProfileResponse } from '../types';

jest.mock('../api/endpoints', () => ({
  profileApi: {
    get: jest.fn(),
    update: jest.fn(),
  },
  clinicalApi: { getPatientRecords: jest.fn().mockResolvedValue({ data: [] }) },
  imagingApi: {
    listScans: jest.fn().mockResolvedValue({ data: [] }),
  },
}));

const mockedProfile = profileApi as jest.Mocked<typeof profileApi>;

function ok<T>(data: T): AxiosResponse<T> {
  return {
    data,
    status: 200,
    statusText: 'OK',
    headers: {},
    config: {} as AxiosResponse['config'],
  };
}

const PATIENT_PROFILE: ProfileResponse = {
  user: {
    user_id: 4,
    email: 'omar@hcis.test',
    role: 'patient',
    is_active: true,
    full_name: 'Omar Hassan',
    patient_id: 1,
    created_at: '2026-09-01T08:00:00Z',
  },
  patient: {
    patient_id: 1,
    user_id: 4,
    full_name: 'Omar Hassan',
    birth_date: '1990-04-12',
    gender: 'male',
    phone: '+20 100 123 4567',
    address: null,
    national_id: null,
    emergency_contact: null,
  },
  staff: null,
};

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        <ProfilePage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe('ProfilePage', () => {
  beforeEach(() => {
    jest.clearAllMocks();
    useAuthStore.getState().login(PATIENT_PROFILE.user, 'patient-jwt');
  });

  it('shows the user info and saves edits, updating the signed-in name', async () => {
    mockedProfile.get.mockResolvedValue(ok(PATIENT_PROFILE));
    const updated: ProfileResponse = {
      ...PATIENT_PROFILE,
      user: { ...PATIENT_PROFILE.user, full_name: 'Omar H. Hassan' },
      patient: {
        ...PATIENT_PROFILE.patient!,
        full_name: 'Omar H. Hassan',
        address: '12 Nile St, Cairo',
      },
    };
    mockedProfile.update.mockResolvedValueOnce(ok(updated));

    renderPage();
    expect(await screen.findByRole('heading', { name: 'Omar Hassan' })).toBeInTheDocument();
    expect(screen.getByText('omar@hcis.test')).toBeInTheDocument();
    expect(screen.getByText('+20 100 123 4567')).toBeInTheDocument();
    expect(screen.getByText('My Imaging Studies')).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: /Edit Profile/i }));
    const name = screen.getByLabelText('Full Name');
    await userEvent.clear(name);
    await userEvent.type(name, 'Omar H. Hassan');
    await userEvent.type(screen.getByLabelText('Address'), '12 Nile St, Cairo');
    expect(screen.queryByLabelText(/Current Password/)).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: /Save Changes/i }));

    await waitFor(() =>
      expect(mockedProfile.update).toHaveBeenCalledWith(
        expect.objectContaining({
          full_name: 'Omar H. Hassan',
          address: '12 Nile St, Cairo',
          phone: '+20 100 123 4567',
        }),
      ),
    );
    expect(mockedProfile.update.mock.calls[0][0]).not.toHaveProperty('email');
    expect(await screen.findByText('Profile updated.')).toBeInTheDocument();
    expect(useAuthStore.getState().user?.full_name).toBe('Omar H. Hassan');
  });

  it('asks for the current password before changing the email', async () => {
    mockedProfile.get.mockResolvedValue(ok(PATIENT_PROFILE));
    renderPage();
    await userEvent.click(await screen.findByRole('button', { name: /Edit Profile/i }));

    const email = screen.getByLabelText('Email');
    await userEvent.clear(email);
    await userEvent.type(email, 'omar.new@hcis.test');
    expect(screen.getByLabelText(/Current Password/)).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: /Save Changes/i }));
    expect(await screen.findByRole('alert')).toHaveTextContent(/current password/i);
    expect(mockedProfile.update).not.toHaveBeenCalled();
  });
});
