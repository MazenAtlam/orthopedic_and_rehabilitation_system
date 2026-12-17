import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertCircle, CheckCircle2, Pencil, UserCircle2, X } from 'lucide-react';
import { extractApiError } from '../../api/client';
import { profileApi } from '../../api/endpoints';
import { PasswordInput } from '../../components/ui/PasswordInput';
import { useAuthStore } from '../../store/authStore';
import type { ProfileResponse, ProfileUpdatePayload } from '../../types';
import { todayIsoDate } from '../../utils/dates';
import { formatDate } from '../../utils/formatters';
import { FieldError } from '../../components/ui/FieldError';
import {
  EMAIL_PLACEHOLDER,
  PHONE_PLACEHOLDER,
  collectErrors,
  validateAddress,
  validateBirthDate,
  validateEmail,
  validateEmergencyContact,
  validateFullName,
  validateNationalId,
  validatePhone,
  validateText,
  fieldClass,
} from '../../utils/validation';

type FormState = {
  email: string;
  current_password: string;
  full_name: string;
  birth_date: string;
  gender: 'male' | 'female';
  phone: string;
  address: string;
  national_id: string;
  emergency_contact: string;
  specialty: string;
};

const inputClass =
  'w-full px-3 py-2 border border-slate-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500';

function toForm(data: ProfileResponse): FormState {
  const p = data.patient;
  const s = data.staff;
  return {
    email: data.user.email,
    current_password: '',
    full_name: p?.full_name ?? s?.full_name ?? '',
    birth_date: p?.birth_date ?? '',
    gender: p?.gender ?? 'male',
    phone: p?.phone ?? s?.phone ?? '',
    address: p?.address ?? '',
    national_id: p?.national_id ?? '',
    emergency_contact: p?.emergency_contact ?? '',
    specialty: s?.specialty ?? '',
  };
}

type FieldErrors = Partial<Record<keyof FormState, string>>;

function validateProfileForm(form: FormState, data: ProfileResponse): FieldErrors {
  const emailChanged = form.email.trim().toLowerCase() !== data.user.email.toLowerCase();
  const common = {
    email: validateEmail(form.email),
    current_password:
      emailChanged && !form.current_password
        ? 'Enter your current password to change the email.'
        : null,
  };
  if (data.patient) {
    return collectErrors({
      ...common,
      full_name: validateFullName(form.full_name),
      birth_date: validateBirthDate(form.birth_date),
      phone: validatePhone(form.phone),
      national_id: validateNationalId(form.national_id, form.birth_date),
      emergency_contact: validateEmergencyContact(form.emergency_contact),
      address: validateAddress(form.address),
    });
  }
  if (data.staff) {
    return collectErrors({
      ...common,
      full_name: validateFullName(form.full_name),
      phone: validatePhone(form.phone),
      specialty: validateText(form.specialty, 'Specialty', { max: 100 }),
    });
  }
  return collectErrors(common);
}

const orNull = (value: string): string | null => (value.trim() ? value.trim() : null);

function buildPayload(form: FormState, data: ProfileResponse): ProfileUpdatePayload {
  const payload: ProfileUpdatePayload = {};
  if (form.email.trim().toLowerCase() !== data.user.email.toLowerCase()) {
    payload.email = form.email.trim();
    payload.current_password = form.current_password;
  }
  if (data.patient) {
    payload.full_name = form.full_name.trim();
    payload.birth_date = form.birth_date;
    payload.gender = form.gender;
    payload.phone = orNull(form.phone);
    payload.address = orNull(form.address);
    payload.national_id = orNull(form.national_id);
    payload.emergency_contact = orNull(form.emergency_contact);
  } else if (data.staff) {
    payload.full_name = form.full_name.trim();
    payload.phone = orNull(form.phone);
    payload.specialty = orNull(form.specialty);
  }
  return payload;
}

const InfoRow: React.FC<{ label: string; value?: string | null; capitalize?: boolean }> = ({
  label,
  value,
  capitalize = false,
}) => (
  <div>
    <dt className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">{label}</dt>
    <dd className={`text-sm text-slate-900 mt-0.5 break-words ${capitalize ? 'capitalize' : ''}`}>
      {value || '—'}
    </dd>
  </div>
);

export const ProfilePage: React.FC = () => {
  const queryClient = useQueryClient();
  const accessToken = useAuthStore((s) => s.accessToken);
  const login = useAuthStore((s) => s.login);
  const [form, setForm] = useState<FormState | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});
  const [submitted, setSubmitted] = useState(false);

  const profileQuery = useQuery({
    queryKey: ['profile'],
    queryFn: async () => (await profileApi.get()).data,
  });

  const saveMutation = useMutation({
    mutationFn: (payload: ProfileUpdatePayload) => profileApi.update(payload),
    onSuccess: (response) => {
      queryClient.setQueryData(['profile'], response.data);
      if (accessToken) login(response.data.user, accessToken);
      setForm(null);
      setError(null);
      setNotice('Profile updated.');
    },
    onError: (err) => setError(extractApiError(err, 'Could not update your profile.')),
  });

  const data = profileQuery.data;
  if (profileQuery.isLoading) {
    return <p className="text-sm text-slate-500">Loading profile...</p>;
  }
  if (!data) {
    return (
      <div
        role="alert"
        className="flex items-center gap-2 rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-700"
      >
        <AlertCircle className="w-4 h-4 shrink-0" />
        {extractApiError(profileQuery.error, 'Could not load your profile.')}
      </div>
    );
  }

  const editing = form !== null;
  const emailChanged = editing && form.email.trim().toLowerCase() !== data.user.email.toLowerCase();
  const set = <K extends keyof FormState>(key: K, value: FormState[K]) =>
    setForm((prev) => {
      if (!prev) return prev;
      const next = { ...prev, [key]: value };
      // After the first submit attempt, re-check on every keystroke.
      if (submitted) setFieldErrors(validateProfileForm(next, data));
      return next;
    });
  const errorProps = (key: keyof FormState, id: string) => ({
    'aria-invalid': Boolean(fieldErrors[key]) || undefined,
    'aria-describedby': fieldErrors[key] ? `${id}-error` : undefined,
  });
  const cls = (key: keyof FormState) => fieldClass(inputClass, Boolean(fieldErrors[key]));

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!form) return;
    setError(null);
    setNotice(null);
    setSubmitted(true);
    const errors = validateProfileForm(form, data);
    setFieldErrors(errors);
    if (Object.keys(errors).length > 0) {
      setError('Please fix the highlighted fields.');
      return;
    }
    saveMutation.mutate(buildPayload(form, data));
  };

  const displayName = data.patient?.full_name ?? data.staff?.full_name ?? data.user.email;

  return (
    <div className="space-y-6 max-w-5xl">
      <div className="flex items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <UserCircle2 className="w-12 h-12 text-blue-600" />
          <div>
            <h1 className="text-2xl font-bold text-slate-900">{displayName}</h1>
            <p className="text-sm text-slate-500 capitalize">
              {data.user.role}
              {data.staff ? ` • ${data.staff.staff_type}` : ''}
            </p>
          </div>
        </div>
        {!editing && (
          <button
            type="button"
            onClick={() => {
              setNotice(null);
              setError(null);
              setFieldErrors({});
              setSubmitted(false);
              setForm(toForm(data));
            }}
            className="flex items-center gap-2 bg-blue-600 hover:bg-blue-700 text-white px-4 py-2.5 rounded-lg text-sm font-medium transition"
          >
            <Pencil className="w-4 h-4" />
            Edit Profile
          </button>
        )}
      </div>

      {notice && (
        <div
          role="status"
          className="flex items-center gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs text-emerald-700"
        >
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          {notice}
        </div>
      )}
      {error && (
        <div
          role="alert"
          className="flex items-center gap-2 rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-700"
        >
          <AlertCircle className="w-4 h-4 shrink-0" />
          {error}
        </div>
      )}

      {!editing ? (
        <div className="bg-white rounded-xl border border-slate-200 p-6">
          <dl className="grid sm:grid-cols-2 lg:grid-cols-3 gap-5">
            <InfoRow label="Email" value={data.user.email} />
            <InfoRow label="Role" value={data.user.role} capitalize />
            <InfoRow
              label="Member Since"
              value={data.user.created_at ? formatDate(data.user.created_at) : null}
            />
            {data.patient && (
              <>
                <InfoRow label="Full Name" value={data.patient.full_name} />
                <InfoRow label="Date of Birth" value={formatDate(data.patient.birth_date)} />
                <InfoRow label="Gender" value={data.patient.gender} capitalize />
                <InfoRow label="Phone" value={data.patient.phone} />
                <InfoRow label="National ID" value={data.patient.national_id} />
                <InfoRow label="Emergency Contact" value={data.patient.emergency_contact} />
                <div className="sm:col-span-2 lg:col-span-3">
                  <InfoRow label="Address" value={data.patient.address} />
                </div>
              </>
            )}
            {data.staff && (
              <>
                <InfoRow label="Full Name" value={data.staff.full_name} />
                <InfoRow label="Staff Type" value={data.staff.staff_type} capitalize />
                <InfoRow label="Specialty" value={data.staff.specialty} />
                <InfoRow label="License No." value={data.staff.license_no} />
                <InfoRow label="Phone" value={data.staff.phone} />
              </>
            )}
          </dl>
        </div>
      ) : (
        <form
          noValidate
          onSubmit={handleSubmit}
          className="bg-white rounded-xl border border-slate-200 p-6 space-y-4"
          aria-label="Edit profile"
        >
          <div className="grid sm:grid-cols-2 gap-4">
            <div>
              <label
                htmlFor="profile-email"
                className="block text-xs font-medium text-slate-700 mb-1"
              >
                Email
              </label>
              <input
                id="profile-email"
                type="email"
                required
                placeholder={EMAIL_PLACEHOLDER}
                value={form.email}
                onChange={(e) => set('email', e.target.value)}
                className={cls('email')}
                {...errorProps('email', 'profile-email')}
              />
              <FieldError id="profile-email-error" message={fieldErrors.email} />
            </div>
            {emailChanged && (
              <div>
                <label
                  htmlFor="profile-current-password"
                  className="block text-xs font-medium text-slate-700 mb-1"
                >
                  Current Password (required to change email)
                </label>
                <PasswordInput
                  id="profile-current-password"
                  autoComplete="current-password"
                  value={form.current_password}
                  onChange={(e) => set('current_password', e.target.value)}
                  className={cls('current_password')}
                  {...errorProps('current_password', 'profile-current-password')}
                />
                <FieldError
                  id="profile-current-password-error"
                  message={fieldErrors.current_password}
                />
              </div>
            )}

            {(data.patient || data.staff) && (
              <div>
                <label
                  htmlFor="profile-name"
                  className="block text-xs font-medium text-slate-700 mb-1"
                >
                  Full Name
                </label>
                <input
                  id="profile-name"
                  required
                  maxLength={150}
                  value={form.full_name}
                  onChange={(e) => set('full_name', e.target.value)}
                  className={cls('full_name')}
                  {...errorProps('full_name', 'profile-name')}
                />
                <FieldError id="profile-name-error" message={fieldErrors.full_name} />
              </div>
            )}
            {(data.patient || data.staff) && (
              <div>
                <label
                  htmlFor="profile-phone"
                  className="block text-xs font-medium text-slate-700 mb-1"
                >
                  Phone
                </label>
                <input
                  id="profile-phone"
                  type="tel"
                  inputMode="numeric"
                  maxLength={20}
                  placeholder={PHONE_PLACEHOLDER}
                  value={form.phone}
                  onChange={(e) => set('phone', e.target.value)}
                  className={cls('phone')}
                  {...errorProps('phone', 'profile-phone')}
                />
                <FieldError id="profile-phone-error" message={fieldErrors.phone} />
              </div>
            )}

            {data.patient && (
              <>
                <div>
                  <label
                    htmlFor="profile-dob"
                    className="block text-xs font-medium text-slate-700 mb-1"
                  >
                    Date of Birth
                  </label>
                  <input
                    id="profile-dob"
                    type="date"
                    required
                    max={todayIsoDate()}
                    value={form.birth_date}
                    onChange={(e) => set('birth_date', e.target.value)}
                    className={cls('birth_date')}
                    {...errorProps('birth_date', 'profile-dob')}
                  />
                  <FieldError id="profile-dob-error" message={fieldErrors.birth_date} />
                </div>
                <div>
                  <label
                    htmlFor="profile-gender"
                    className="block text-xs font-medium text-slate-700 mb-1"
                  >
                    Gender
                  </label>
                  <select
                    id="profile-gender"
                    value={form.gender}
                    onChange={(e) => set('gender', e.target.value as 'male' | 'female')}
                    className={`${inputClass} bg-white`}
                  >
                    <option value="male">Male</option>
                    <option value="female">Female</option>
                  </select>
                </div>
                <div>
                  <label
                    htmlFor="profile-national-id"
                    className="block text-xs font-medium text-slate-700 mb-1"
                  >
                    National ID
                  </label>
                  <input
                    id="profile-national-id"
                    inputMode="numeric"
                    maxLength={14}
                    placeholder="14 digits"
                    value={form.national_id}
                    onChange={(e) => set('national_id', e.target.value)}
                    className={cls('national_id')}
                    {...errorProps('national_id', 'profile-national-id')}
                  />
                  <FieldError id="profile-national-id-error" message={fieldErrors.national_id} />
                </div>
                <div>
                  <label
                    htmlFor="profile-emergency"
                    className="block text-xs font-medium text-slate-700 mb-1"
                  >
                    Emergency Contact
                  </label>
                  <input
                    id="profile-emergency"
                    maxLength={150}
                    placeholder="Name - 01XXXXXXXXX"
                    value={form.emergency_contact}
                    onChange={(e) => set('emergency_contact', e.target.value)}
                    className={cls('emergency_contact')}
                    {...errorProps('emergency_contact', 'profile-emergency')}
                  />
                  <FieldError
                    id="profile-emergency-error"
                    message={fieldErrors.emergency_contact}
                  />
                </div>
                <div className="sm:col-span-2">
                  <label
                    htmlFor="profile-address"
                    className="block text-xs font-medium text-slate-700 mb-1"
                  >
                    Address
                  </label>
                  <textarea
                    id="profile-address"
                    rows={2}
                    maxLength={500}
                    value={form.address}
                    onChange={(e) => set('address', e.target.value)}
                    className={cls('address')}
                    {...errorProps('address', 'profile-address')}
                  />
                  <FieldError id="profile-address-error" message={fieldErrors.address} />
                </div>
              </>
            )}

            {data.staff && (
              <div>
                <label
                  htmlFor="profile-specialty"
                  className="block text-xs font-medium text-slate-700 mb-1"
                >
                  Specialty
                </label>
                <input
                  id="profile-specialty"
                  maxLength={100}
                  value={form.specialty}
                  onChange={(e) => set('specialty', e.target.value)}
                  className={cls('specialty')}
                  {...errorProps('specialty', 'profile-specialty')}
                />
                <FieldError id="profile-specialty-error" message={fieldErrors.specialty} />
              </div>
            )}
          </div>
          {data.staff && (
            <p className="text-[11px] text-slate-500">
              Staff type and license number are managed by an administrator.
            </p>
          )}

          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={() => {
                setForm(null);
                setError(null);
                setFieldErrors({});
              }}
              className="flex items-center gap-1.5 px-4 py-2 text-sm text-slate-600 hover:bg-slate-100 rounded-lg"
            >
              <X className="w-4 h-4" />
              Cancel
            </button>
            <button
              type="submit"
              disabled={saveMutation.isPending}
              className="px-4 py-2 text-sm bg-blue-600 text-white rounded-lg hover:bg-blue-700 disabled:opacity-60"
            >
              {saveMutation.isPending ? 'Saving...' : 'Save Changes'}
            </button>
          </div>
        </form>
      )}
    </div>
  );
};
