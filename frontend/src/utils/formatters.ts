export const toAmount = (amount: number | string | null | undefined): number => {
  if (typeof amount === 'number') {
    return Number.isFinite(amount) ? amount : 0;
  }
  if (typeof amount === 'string') {
    const parsed = Number(amount);
    return Number.isFinite(parsed) ? parsed : 0;
  }
  return 0;
};

export const formatCurrency = (amount: number | string | null | undefined): string => {
  const numeric = toAmount(amount);
  return new Intl.NumberFormat('en-US', {
    style: 'currency',
    currency: 'EGP',
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(numeric);
};

/**
 * Time rule: the API stores and returns every timestamp in UTC. Only display
 * converts it, to the browser's own time zone, detected automatically.
 */
export const userTimeZone = (): string => {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';
  } catch {
    return 'UTC';
  }
};

/**
 * Date-only values (birth date, study date, "YYYY-MM-DD") are calendar dates,
 * not instants, so they are shown as-is and never shifted by a time zone.
 */
export const formatDate = (isoString: string): string => {
  if (!isoString) return '—';
  const dateOnly = /^\d{4}-\d{2}-\d{2}$/.test(isoString);
  const parsed = new Date(dateOnly ? `${isoString}T00:00:00Z` : isoString);
  if (Number.isNaN(parsed.getTime())) return isoString;
  return parsed.toLocaleDateString('en-US', {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    ...(dateOnly ? { timeZone: 'UTC' } : {}),
  });
};

/** A UTC instant shown in the viewer's time zone, with the zone's short name. */
export const formatDateTime = (isoString: string, timeZone: string = userTimeZone()): string => {
  if (!isoString) return '—';
  const parsed = new Date(isoString);
  if (Number.isNaN(parsed.getTime())) return isoString;
  return parsed.toLocaleString('en-US', {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    timeZone,
    timeZoneName: 'short',
  });
};

/** Time of day of a UTC instant in the viewer's time zone, e.g. "10:00 AM GMT+2". */
export const formatTime = (isoString: string, timeZone: string = userTimeZone()): string => {
  if (!isoString) return '—';
  const parsed = new Date(isoString);
  if (Number.isNaN(parsed.getTime())) return isoString;
  return parsed.toLocaleTimeString('en-US', {
    hour: '2-digit',
    minute: '2-digit',
    timeZone,
    timeZoneName: 'short',
  });
};
