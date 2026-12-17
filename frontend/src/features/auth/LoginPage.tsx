import React, { useState } from 'react';
import { useNavigate, Link, useLocation } from 'react-router-dom';
import axios from 'axios';
import { queryClient } from '../../api/queryClient';
import { extractApiError } from '../../api/client';
import { authApi } from '../../api/endpoints';
import { useAuthStore } from '../../store/authStore';
import { PasswordInput } from '../../components/ui/PasswordInput';
import { validateEmail, EMAIL_PLACEHOLDER } from '../../utils/validation';
import { SHOW_DEV_MAILBOX } from '../../api/env';
import { AuthCard, DevMailboxHint, ErrorAlert, SuccessAlert } from './AuthCard';

const errorCode = (err: unknown): string | undefined =>
  axios.isAxiosError(err) ? err.response?.data?.error?.code : undefined;

export const LoginPage: React.FC = () => {
  const location = useLocation();
  const incoming = location.state as { email?: string; notice?: string } | null;
  const [email, setEmail] = useState(incoming?.email ?? '');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(incoming?.notice ?? null);
  const [unverified, setUnverified] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isResending, setIsResending] = useState(false);
  const login = useAuthStore((s) => s.login);
  const navigate = useNavigate();

  const handleStandardLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    setUnverified(false);
    setIsSubmitting(true);
    try {
      const response = await authApi.login(email.trim(), password);
      queryClient.clear();
      login(response.data.user, response.data.access_token);
      navigate('/dashboard', { replace: true });
    } catch (err) {
      setUnverified(errorCode(err) === 'email_not_verified');
      setError(extractApiError(err, 'Invalid email or password.'));
    } finally {
      setIsSubmitting(false);
    }
  };

  const resend = async () => {
    setIsResending(true);
    try {
      const response = await authApi.resendVerification(email.trim());
      setError(null);
      setUnverified(false);
      setNotice(response.data.message);
    } catch (err) {
      setError(extractApiError(err, 'Could not send a new verification email.'));
    } finally {
      setIsResending(false);
    }
  };

  return (
    <AuthCard title="OrthoRehab HIS" subtitle="Orthopedic & Rehabilitation Information System">
      <ErrorAlert message={error} />
      {(unverified || (SHOW_DEV_MAILBOX && email.trim() !== '' && !validateEmail(email))) && (
        <button
          type="button"
          onClick={resend}
          disabled={isResending}
          className="mb-4 w-full rounded-lg border border-blue-200 bg-blue-50 py-2 text-xs font-medium text-blue-700 hover:bg-blue-100 disabled:opacity-60"
        >
          {isResending ? 'Sending...' : 'Resend verification email'}
        </button>
      )}
      <SuccessAlert message={notice}>
        <DevMailboxHint />
      </SuccessAlert>

      <form onSubmit={handleStandardLogin} className="space-y-4">
        <div>
          <label htmlFor="login-email" className="block text-sm font-medium text-slate-700 mb-1">
            Email Address
          </label>
          <input
            id="login-email"
            type="email"
            required
            autoComplete="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder={EMAIL_PLACEHOLDER}
            className="w-full px-3.5 py-2.5 rounded-lg border border-slate-300 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
          />
        </div>
        <div>
          <div className="flex items-center justify-between mb-1">
            <label htmlFor="login-password" className="block text-sm font-medium text-slate-700">
              Password
            </label>
            <Link
              to="/forgot-password"
              state={{ email: email.trim() }}
              className="text-xs text-blue-600 font-medium hover:underline"
            >
              Forgot password?
            </Link>
          </div>
          <PasswordInput
            id="login-password"
            required
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="••••••••"
            className="w-full px-3.5 py-2.5 rounded-lg border border-slate-300 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
          />
        </div>
        <button
          type="submit"
          disabled={isSubmitting}
          className="w-full bg-blue-600 hover:bg-blue-700 disabled:opacity-60 text-white font-medium py-2.5 rounded-lg text-sm transition"
        >
          {isSubmitting ? 'Signing In...' : 'Sign In'}
        </button>
      </form>

      <p className="mt-6 text-center text-xs text-slate-500">
        New patient?{' '}
        <Link to="/register" className="text-blue-600 font-medium hover:underline">
          Register for Patient Portal
        </Link>
      </p>
    </AuthCard>
  );
};
