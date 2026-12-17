import React, { useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { KeyRound } from 'lucide-react';
import { extractApiError } from '../../api/client';
import { authApi } from '../../api/endpoints';
import { FieldError } from '../../components/ui/FieldError';
import { EMAIL_PLACEHOLDER, validateEmail, fieldClass } from '../../utils/validation';
import { AuthCard, DevMailboxHint, ErrorAlert, SuccessAlert } from './AuthCard';

/** C10 step 1: request a password-reset email. */
export const ForgotPasswordPage: React.FC = () => {
  const location = useLocation();
  const [email, setEmail] = useState((location.state as { email?: string } | null)?.email ?? '');
  const [fieldError, setFieldError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [sent, setSent] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    const problem = validateEmail(email);
    setFieldError(problem);
    if (problem) return;
    setIsSubmitting(true);
    try {
      setSent((await authApi.forgotPassword(email.trim())).data.message);
    } catch (err) {
      setError(extractApiError(err, 'Could not send the reset email.'));
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <AuthCard
      title="Forgot password"
      subtitle="We will email you a secure reset link"
      icon={<KeyRound className="w-6 h-6" />}
    >
      <ErrorAlert message={error} />
      <SuccessAlert message={sent}>
        <DevMailboxHint />
      </SuccessAlert>
      <form noValidate onSubmit={handleSubmit} className="space-y-4">
        <div>
          <label htmlFor="forgot-email" className="block text-xs font-medium text-slate-700 mb-1">
            Account Email
          </label>
          <input
            id="forgot-email"
            type="email"
            required
            autoComplete="email"
            placeholder={EMAIL_PLACEHOLDER}
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            aria-invalid={Boolean(fieldError) || undefined}
            aria-describedby={fieldError ? 'forgot-email-error' : undefined}
            className={fieldClass(
              'w-full px-3.5 py-2.5 rounded-lg border border-slate-300 text-sm',
              Boolean(fieldError),
            )}
          />
          <FieldError id="forgot-email-error" message={fieldError} />
        </div>
        <button
          type="submit"
          disabled={isSubmitting}
          className="w-full bg-blue-600 hover:bg-blue-700 disabled:opacity-60 text-white font-medium py-2.5 rounded-lg text-sm transition"
        >
          {isSubmitting ? 'Sending...' : 'Send reset link'}
        </button>
      </form>
      <p className="mt-5 text-center text-xs text-slate-500">
        Remembered it?{' '}
        <Link to="/login" className="text-blue-600 font-medium hover:underline">
          Back to sign in
        </Link>
      </p>
    </AuthCard>
  );
};
