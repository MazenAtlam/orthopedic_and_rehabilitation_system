import {
  formatCurrency,
  formatDate,
  formatDateTime,
  formatTime,
  toAmount,
  userTimeZone,
} from '../utils/formatters';

describe('formatters utility', () => {
  it('parses numbers and backend Decimal strings safely in toAmount', () => {
    expect(toAmount(300)).toBe(300);
    expect(toAmount('500.25')).toBe(500.25);
    expect(toAmount(null)).toBe(0);
    expect(toAmount('not-a-number')).toBe(0);
  });

  it('formats EGP currency for both numbers and Decimal strings', () => {
    expect(formatCurrency('300.00')).toContain('EGP');
    expect(formatCurrency('300.00')).toContain('300.00');
    expect(formatCurrency(1250.5)).toContain('1,250.50');
  });

  it('formats ISO date-only strings without timezone drift', () => {
    expect(formatDate('2026-11-25')).toBe('Nov 25, 2026');
    expect(formatDate('')).toBe('—');
  });

  it('formats full ISO date-time strings and handles empty values', () => {
    expect(formatDateTime('2026-11-25T10:30:00Z')).toContain('Nov');
    expect(formatDateTime('')).toBe('—');
  });

  it('shows UTC instants in the viewer time zone, with its name', () => {
    // Same stored instant (UTC), displayed for three different browsers.
    expect(formatDateTime('2026-12-10T23:30:00Z', 'UTC')).toBe('Dec 10, 11:30 PM UTC');
    expect(formatDateTime('2026-12-10T23:30:00Z', 'Africa/Cairo')).toBe('Dec 11, 01:30 AM GMT+2');
    expect(formatDateTime('2026-12-10T23:30:00Z', 'America/New_York')).toBe('Dec 10, 06:30 PM EST');
    expect(formatTime('2026-11-27T11:00:00Z', 'Africa/Cairo')).toBe('01:00 PM GMT+2');
  });

  it('detects the browser time zone instead of hardcoding one', () => {
    expect(userTimeZone()).toBe(Intl.DateTimeFormat().resolvedOptions().timeZone);
    expect(formatTime('2026-11-27T11:00:00Z')).toBe('11:00 AM UTC'); // Jest runs in UTC
  });
});
