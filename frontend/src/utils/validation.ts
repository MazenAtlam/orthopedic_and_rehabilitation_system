/**
 * Client-side field validation. Mirrors backend/app/schemas/validators.py so the
 * user sees the same, specific message before the request is sent. Each
 * function returns an error string, or null when the value is valid.
 */

export const PHONE_DIGITS = 11;
export const EMAIL_PLACEHOLDER = 'username@example.com';
export const PHONE_PLACEHOLDER = '01XXXXXXXXX';

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;
const NAME_PATTERN = /^\p{L}+(?:[ '.-]+\p{L}+)*\.?$/u;

type Options = { required?: boolean };

const isBlank = (value: string | null | undefined): boolean => !value || !value.trim();

export function validateEmail(value: string, { required = true }: Options = {}): string | null {
  if (isBlank(value)) return required ? 'Email is required.' : null;
  if (value.trim().length > 254) return 'Email must be 254 characters or fewer.';
  if (!EMAIL_PATTERN.test(value.trim()))
    return `Enter a valid email address, like ${EMAIL_PLACEHOLDER}.`;
  return null;
}

export function validatePhone(value: string, { required = false }: Options = {}): string | null {
  if (isBlank(value)) return required ? 'Phone is required.' : null;
  const v = value.trim();
  if (!/^\d+$/.test(v)) return 'Must contain digits 0-9 only (no spaces, +, - or other symbols).';
  if (v.length !== PHONE_DIGITS)
    return `Must be exactly ${PHONE_DIGITS} digits (you entered ${v.length}).`;
  if (!/^01[0125]/.test(v))
    return 'Must be an Egyptian mobile number starting with 010, 011, 012 or 015.';
  return null;
}

export function validateFullName(value: string, { required = true }: Options = {}): string | null {
  if (isBlank(value)) return required ? 'Full name is required.' : null;
  const v = value.trim().replace(/\s+/g, ' ');
  if (v.length < 3) return 'Must be at least 3 characters.';
  if (v.length > 150) return 'Must be 150 characters or fewer.';
  if (!NAME_PATTERN.test(v))
    return "Use letters only, with spaces, apostrophes ('), dots or hyphens between words.";
  return null;
}

/** Egyptian national ID: 14 digits, century digit 2/3, then YYMMDD of birth. */
export function validateNationalId(
  value: string,
  birthDate?: string | null,
  { required = false }: Options = {},
): string | null {
  if (isBlank(value)) return required ? 'National ID is required.' : null;
  const v = value.trim();
  if (!/^\d+$/.test(v)) return 'Must contain digits 0-9 only.';
  if (v.length !== 14) return `Must be exactly 14 digits (you entered ${v.length}).`;
  const century = v[0] === '2' ? 1900 : v[0] === '3' ? 2000 : null;
  if (century === null) return 'First digit must be 2 (born 1900-1999) or 3 (born 2000 or later).';
  const year = century + Number(v.slice(1, 3));
  const month = Number(v.slice(3, 5));
  const day = Number(v.slice(5, 7));
  const encoded = new Date(Date.UTC(year, month - 1, day));
  if (
    encoded.getUTCFullYear() !== year ||
    encoded.getUTCMonth() !== month - 1 ||
    encoded.getUTCDate() !== day
  ) {
    return 'Digits 2-7 must be a valid birth date (YYMMDD).';
  }
  if (birthDate) {
    const iso = `${year}-${String(month).padStart(2, '0')}-${String(day).padStart(2, '0')}`;
    if (iso !== birthDate)
      return 'Birth date encoded in the national ID does not match the date of birth.';
  }
  return null;
}

export function validateBirthDate(value: string, { required = true }: Options = {}): string | null {
  if (isBlank(value)) return required ? 'Date of birth is required.' : null;
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return 'Enter a valid date.';
  const today = new Date().toISOString().slice(0, 10);
  if (value > today) return 'Date of birth cannot be in the future.';
  const limit = new Date();
  limit.setFullYear(limit.getFullYear() - 120);
  if (value < limit.toISOString().slice(0, 10)) return 'Age must be 120 years or less.';
  return null;
}

export function validateAddress(value: string, { required = false }: Options = {}): string | null {
  if (isBlank(value)) return required ? 'Address is required.' : null;
  const n = value.trim().length;
  if (n < 5) return 'Must be at least 5 characters.';
  if (n > 500) return 'Must be 500 characters or fewer.';
  return null;
}

/** "Name - 01XXXXXXXXX" */
export function validateEmergencyContact(
  value: string,
  { required = false }: Options = {},
): string | null {
  if (isBlank(value)) return required ? 'Emergency contact is required.' : null;
  const match = /^(.+?)\s*[-–:,]\s*(\S+)$/.exec(value.trim());
  if (!match) return 'Use the format "Name - 01XXXXXXXXX".';
  const nameError = validateFullName(match[1]);
  if (nameError) return `Contact name: ${nameError}`;
  const phoneError = validatePhone(match[2], { required: true });
  if (phoneError) return `Contact phone: ${phoneError}`;
  return null;
}

export function validateText(
  value: string,
  label: string,
  { required = false, max = 100 }: Options & { max?: number } = {},
): string | null {
  if (isBlank(value)) return required ? `${label} is required.` : null;
  if (value.trim().length > max) return `Must be ${max} characters or fewer.`;
  return null;
}

/** Drops null entries; an empty result means the form is valid. */
export function collectErrors<K extends string>(
  checks: Record<K, string | null>,
): Partial<Record<K, string>> {
  const out: Partial<Record<K, string>> = {};
  (Object.keys(checks) as K[]).forEach((key) => {
    const message = checks[key];
    if (message) out[key] = message;
  });
  return out;
}

/** Input classes with a red border when the field has an error. */
export const fieldClass = (base: string, hasError: boolean): string =>
  hasError ? `${base} border-rose-400 focus:ring-rose-400` : base;
