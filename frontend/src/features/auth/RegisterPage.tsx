import React, { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { MailCheck } from 'lucide-react';
import { queryClient } from '../../api/queryClient';
import { extractApiError } from '../../api/client';
import { authApi } from '../../api/endpoints';
import { useAuthStore } from '../../store/authStore';
import { PasswordInput } from '../../components/ui/PasswordInput';
import { FieldError } from '../../components/ui/FieldError';
import {
  EMAIL_PLACEHOLDER,
  PHONE_PLACEHOLDER,
  collectErrors,
  validateBirthDate,
  validateEmail,
  validateFullName,
  validatePhone,
  fieldClass,
} from '../../utils/validation';
import { todayIsoDate } from '../../utils/dates';
import { AuthCard, DevMailboxHint, ErrorAlert, SuccessAlert } from './AuthCard';

type Field = 'full_name' | 'birth_date' | 'phone' | 'email' | 'password';

const base = 'w-full px-3.5 py-2 rounded-lg border border-slate-300 text-sm';

export const RegisterPage: React.FC = () => {
  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [phone, setPhone] = useState('');
  const [dob, setDob] = useState('');
  const [gender, setGender] = useState<'male' | 'female'>('male');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<Partial<Record<Field, string>>>({});
  const [sentTo, setSentTo] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const login = useAuthStore((s) => s.login);
  const navigate = useNavigate();

  const validate = () =>
    collectErrors<Field>({
      full_name: validateFullName(fullName),
      birth_date: validateBirthDate(dob),
      phone: validatePhone(phone),
      email: validateEmail(email),
      password: password.length < 8 ? 'Must be at least 8 characters.' : null,
    });

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    const errors = validate();
    setFieldErrors(errors);
    if (Object.keys(errors).length > 0) return;
    setIsSubmitting(true);
    try {
      const normalizedEmail = email.trim();
      const registered = await authApi.register({
        full_name: fullName.trim().replace(/\s+/g, ' '),
        email: normalizedEmail,
        password,
        birth_date: dob,
        gender,
        phone: phone.trim() || null,
      });
      if (registered.data.verification_required) {
        // C9: the account opens only after the emailed link is used.
        setSentTo(normalizedEmail);
        return;
      }
      const loginResponse = await authApi.login(normalizedEmail, password);
      queryClient.clear();
      login(loginResponse.data.user, loginResponse.data.access_token);
      navigate('/dashboard', { replace: true });
    } catch (err) {
      setError(extractApiError(err, 'Registration failed. Please check your details.'));
    } finally {
      setIsSubmitting(false);
    }
  };

  const resend = async () => {
    if (!sentTo) return;
    try {
      setNotice((await authApi.resendVerification(sentTo)).data.message);
    } catch (err) {
      setError(extractApiError(err, 'Could not send a new verification email.'));
    }
  };

  if (sentTo) {
    return (
      <AuthCard
        title="Check your email"
        subtitle="One more step to open your patient portal"
        icon={<MailCheck className="w-6 h-6" />}
      >
        <ErrorAlert message={error} />
        <SuccessAlert message={notice} />
        <p className="text-sm text-slate-700 leading-6">
          We sent a verification link to <strong>{sentTo}</strong>. Open the email and press{' '}
          <strong>Verify email</strong>, then sign in. The link expires in 30 minutes.
        </p>
        <div className="mt-4 space-y-3">
          <DevMailboxHint />
          <button
            type="button"
            onClick={resend}
            className="w-full rounded-lg border border-slate-300 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            Resend verification email
          </button>
          <Link
            to="/login"
            state={{ email: sentTo }}
            className="block text-center text-xs text-blue-600 font-medium hover:underline"
          >
            Back to sign in
          </Link>
        </div>
      </AuthCard>
    );
  }

  const aria = (key: Field, id: string) => ({
    'aria-invalid': Boolean(fieldErrors[key]) || undefined,
    'aria-describedby': fieldErrors[key] ? `${id}-error` : undefined,
  });

  return (
    <AuthCard title="Patient Registration" subtitle="Create your personal health portal account">
      <ErrorAlert message={error} />

      <form noValidate onSubmit={handleSubmit} className="space-y-3.5">
        <div>
          <label htmlFor="reg-fullname" className="block text-xs font-medium text-slate-700 mb-1">
            Full Name
          </label>
          <input
            id="reg-fullname"
            type="text"
            required
            autoComplete="name"
            value={fullName}
            onChange={(e) => setFullName(e.target.value)}
            className={fieldClass(base, Boolean(fieldErrors.full_name))}
            {...aria('full_name', 'reg-fullname')}
          />
          <FieldError id="reg-fullname-error" message={fieldErrors.full_name} />
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label htmlFor="reg-dob" className="block text-xs font-medium text-slate-700 mb-1">
              Date of Birth
            </label>
            <input
              id="reg-dob"
              type="date"
              required
              max={todayIsoDate()}
              value={dob}
              onChange={(e) => setDob(e.target.value)}
              className={fieldClass(base, Boolean(fieldErrors.birth_date))}
              {...aria('birth_date', 'reg-dob')}
            />
            <FieldError id="reg-dob-error" message={fieldErrors.birth_date} />
          </div>
          <div>
            <label htmlFor="reg-gender" className="block text-xs font-medium text-slate-700 mb-1">
              Gender
            </label>
            <select
              id="reg-gender"
              value={gender}
              onChange={(e) => setGender(e.target.value as 'male' | 'female')}
              className={`${base} bg-white`}
            >
              <option value="male">Male</option>
              <option value="female">Female</option>
            </select>
          </div>
        </div>
        <div>
          <label htmlFor="reg-phone" className="block text-xs font-medium text-slate-700 mb-1">
            Phone (Optional)
          </label>
          <input
            id="reg-phone"
            type="tel"
            inputMode="numeric"
            maxLength={20}
            placeholder={PHONE_PLACEHOLDER}
            value={phone}
            onChange={(e) => setPhone(e.target.value)}
            className={fieldClass(base, Boolean(fieldErrors.phone))}
            {...aria('phone', 'reg-phone')}
          />
          <FieldError id="reg-phone-error" message={fieldErrors.phone} />
        </div>
        <div>
          <label htmlFor="reg-email" className="block text-xs font-medium text-slate-700 mb-1">
            Email
          </label>
          <input
            id="reg-email"
            type="email"
            required
            autoComplete="email"
            placeholder={EMAIL_PLACEHOLDER}
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            className={fieldClass(base, Boolean(fieldErrors.email))}
            {...aria('email', 'reg-email')}
          />
          <FieldError id="reg-email-error" message={fieldErrors.email} />
        </div>
        <div>
          <label htmlFor="reg-password" className="block text-xs font-medium text-slate-700 mb-1">
            Password
          </label>
          <PasswordInput
            id="reg-password"
            required
            minLength={8}
            autoComplete="new-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            className={fieldClass(base, Boolean(fieldErrors.password))}
            {...aria('password', 'reg-password')}
          />
          <FieldError id="reg-password-error" message={fieldErrors.password} />
        </div>
        <button
          type="submit"
          disabled={isSubmitting}
          className="w-full bg-blue-600 hover:bg-blue-700 disabled:opacity-60 text-white font-medium py-2.5 rounded-lg text-sm transition mt-2"
        >
          {isSubmitting ? 'Creating Account...' : 'Create Account'}
        </button>
      </form>

      <p className="mt-5 text-center text-xs text-slate-500">
        Already registered?{' '}
        <Link to="/login" className="text-blue-600 font-medium hover:underline">
          Sign in
        </Link>
      </p>
    </AuthCard>
  );
};
