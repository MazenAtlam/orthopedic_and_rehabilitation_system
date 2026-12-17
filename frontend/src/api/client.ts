import axios from 'axios';
import { API_BASE_URL } from './env';
import { useAuthStore } from '../store/authStore';

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  withCredentials: true,
  headers: {
    'Content-Type': 'application/json',
  },
});

const AUTH_BYPASS_PATHS = [
  '/auth/login',
  '/auth/register',
  '/auth/refresh',
  '/auth/logout',
  '/auth/reset-password',
];

apiClient.interceptors.request.use((config) => {
  const token = useAuthStore.getState().accessToken;
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

// Fetch streams and ordinary requests may expire together. Share one refresh
// and never restore a session that was closed while the request was in flight.
let pending: { token: string | null; request: Promise<string> } | undefined;

export function refreshSession(token: string | null): Promise<string> {
  if (pending?.token === token) return pending.request;
  const request = axios
    .post(`${API_BASE_URL}/auth/refresh`, {}, { withCredentials: true })
    .then(({ data }) => {
      const state = useAuthStore.getState();
      if (state.accessToken !== token) throw new Error('Session changed');
      if (!data.access_token || data.access_token === token) throw new Error('Invalid refresh');
      if (data.user) state.login(data.user, data.access_token);
      else state.setAccessToken(data.access_token);
      return data.access_token as string;
    })
    .catch((error) => {
      if (
        useAuthStore.getState().accessToken === token &&
        [401, 403, 422].includes(error.response?.status)
      ) {
        useAuthStore.getState().logout();
      }
      throw error;
    })
    .finally(() => {
      if (pending?.request === request) pending = undefined;
    });
  pending = { token, request };
  return request;
}

apiClient.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalRequest = error.config;
    const url = String(originalRequest?.url ?? '');
    const isAuthEndpoint = AUTH_BYPASS_PATHS.some((path) => url.includes(path));

    if (
      error.response?.status === 401 &&
      originalRequest &&
      !originalRequest._retry &&
      !isAuthEndpoint
    ) {
      originalRequest._retry = true;
      try {
        const token = useAuthStore.getState().accessToken;
        if (token && originalRequest.headers.Authorization !== `Bearer ${token}`) {
          return Promise.reject(error);
        }
        const newAccessToken = await refreshSession(token);
        originalRequest.headers.Authorization = `Bearer ${newAccessToken}`;
        return apiClient(originalRequest);
      } catch {
        return Promise.reject(error);
      }
    }
    return Promise.reject(error);
  },
);

export function extractApiError(
  err: unknown,
  fallback = 'Request failed. Please try again.',
): string {
  if (axios.isAxiosError(err)) {
    const payload = err.response?.data?.error;
    if (payload) {
      if (Array.isArray(payload.details) && payload.details.length > 0) {
        return payload.details
          .map((item: { field?: string; message?: string }) =>
            item.field ? `${item.field}: ${item.message}` : item.message,
          )
          .join(' • ');
      }
      if (typeof payload.message === 'string' && payload.message.trim()) {
        return payload.message;
      }
    }
    if (typeof err.message === 'string' && err.message.trim()) {
      return err.message;
    }
  }
  if (err instanceof Error && err.message.trim()) {
    return err.message;
  }
  return fallback;
}
