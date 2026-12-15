import React, { useEffect, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { MailCheck } from 'lucide-react';
import { extractApiError } from '../../api/client';
import { authApi } from '../../api/endpoints';
import { AuthCard, ErrorAlert, SuccessAlert } from './AuthCard';

/** C9: opened from the "Verify email" button in the email. */
export const VerifyEmailPage: React.FC = () => {
  const [params] = useSearchParams();
  const token = params.get('token') ?? '';
  const [state, setState] = useState<'working' | 'done' | 'failed'>(token ? 'working' : 'failed');
  const [message, setMessage] = useState<string | null>(
    token ? null : 'This verification link is incomplete. Request a new one from the sign-in page.',
  );
  const [email, setEmail] = useState('');
  const started = useRef(false);

  useEffect(() => {
    // The token is single-use: StrictMode's double effect must not spend it twice.
    if (!token || started.current) return;
    started.current = true;
    authApi
      .verifyEmail(token)
      .then((response) => {
        setEmail(response.data.email);
        setMessage(response.data.message);
        setState('done');
      })
      .catch((err) => {
        setMessage(extractApiError(err, 'This link is invalid or has expired.'));
        setState('failed');
      });
  }, [token]);

  return (
    <AuthCard
      title="Email verification"
      subtitle="Confirming your account email"
      icon={<MailCheck className="w-6 h-6" />}
    >
      {state === 'working' && <p className="text-sm text-slate-600">Verifying your email...</p>}
      {state === 'done' && <SuccessAlert message={message} />}
      {state === 'failed' && <ErrorAlert message={message} />}
      {state !== 'working' && (
        <Link
          to="/login"
          state={state === 'done' ? { email } : undefined}
          className="block w-full text-center bg-blue-600 hover:bg-blue-700 text-white font-medium py-2.5 rounded-lg text-sm transition"
        >
          Go to sign in
        </Link>
      )}
    </AuthCard>
  );
};
