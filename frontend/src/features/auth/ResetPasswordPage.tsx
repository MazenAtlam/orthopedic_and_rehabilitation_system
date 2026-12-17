import React, { useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { KeyRound } from 'lucide-react';
import { extractApiError } from '../../api/client';
import { authApi } from '../../api/endpoints';
import { PasswordInput } from '../../components/ui/PasswordInput';
import { useAuthStore } from '../../store/authStore';
import { AuthCard, ErrorAlert, SuccessAlert } from './AuthCard';

const MIN_PASSWORD_LENGTH = 8;

/** C10 step 2: opened from the "Reset password" button in the email. */
export const ResetPasswordPage: React.FC = () => {
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const token = params.get('token') ?? '';

  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const mismatch = confirmPassword.length > 0 && confirmPassword !== newPassword;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (newPassword.length < MIN_PASSWORD_LENGTH) {
      setError(`New password must be at least ${MIN_PASSWORD_LENGTH} characters.`);
      return;
    }
    if (newPassword !== confirmPassword) {
      setError('Passwords do not match.');
      return;
    }
    setIsSubmitting(true);
    try {
      const response = await authApi.resetPassword({
        token,
        new_password: newPassword,
        confirm_password: confirmPassword,
      });
      // The server has ended every session of this account (password version
      // changed); drop any session this browser still holds as well.
      useAuthStore.getState().logout();
      setSuccess(response.data.message);
      setNewPassword('');
      setConfirmPassword('');
    } catch (err) {
      setError(extractApiError(err, 'Could not reset the password.'));
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <AuthCard
      title="Reset Password"
      subtitle="Choose a new password for your account"
      icon={<KeyRound className="w-6 h-6" />}
    >
      <ErrorAlert message={error} />

      {!token ? (
        <div className="space-y-4 text-sm text-slate-700">
          <p>
            Password resets work through a secure link sent by email. Request a link, then press{' '}
            <strong>Reset password</strong> in that email.
          </p>
          <Link
            to="/forgot-password"
            className="block w-full text-center bg-blue-600 hover:bg-blue-700 text-white font-medium py-2.5 rounded-lg text-sm transition"
          >
            Email me a reset link
          </Link>
        </div>
      ) : success ? (
        <div className="space-y-4">
          <SuccessAlert message={success} />
          <button
            type="button"
            onClick={() => navigate('/login', { replace: true })}
            className="w-full bg-blue-600 hover:bg-blue-700 text-white font-medium py-2.5 rounded-lg text-sm transition"
          >
            Back to Sign In
          </button>
        </div>
      ) : (
        <form onSubmit={handleSubmit} className="space-y-4" noValidate>
          <div>
            <label
              htmlFor="reset-new-password"
              className="block text-sm font-medium text-slate-700 mb-1"
            >
              New Password
            </label>
            <PasswordInput
              id="reset-new-password"
              required
              minLength={MIN_PASSWORD_LENGTH}
              autoComplete="new-password"
              placeholder="Min 8 characters"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              className="w-full px-3.5 py-2.5 rounded-lg border border-slate-300 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
          </div>
          <div>
            <label
              htmlFor="reset-confirm-password"
              className="block text-sm font-medium text-slate-700 mb-1"
            >
              Confirm Password
            </label>
            <PasswordInput
              id="reset-confirm-password"
              required
              autoComplete="new-password"
              aria-invalid={mismatch}
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              className={`w-full px-3.5 py-2.5 rounded-lg border text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 ${
                mismatch ? 'border-rose-400' : 'border-slate-300'
              }`}
            />
            {mismatch && <p className="mt-1 text-[11px] text-rose-600">Passwords do not match.</p>}
          </div>
          <button
            type="submit"
            disabled={isSubmitting}
            className="w-full bg-blue-600 hover:bg-blue-700 disabled:opacity-60 text-white font-medium py-2.5 rounded-lg text-sm transition"
          >
            {isSubmitting ? 'Resetting...' : 'Reset Password'}
          </button>
        </form>
      )}

      <p className="mt-6 text-center text-xs text-slate-500">
        Remembered it?{' '}
        <Link to="/login" className="text-blue-600 font-medium hover:underline">
          Sign in
        </Link>
      </p>
    </AuthCard>
  );
};
