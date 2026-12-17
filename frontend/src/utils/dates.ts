// All dates are UTC (the API rule). The clinic date picker therefore uses the
// UTC calendar date; times are converted to the user's zone only for display.
export function todayIsoDate(now: Date = new Date()): string {
  return now.toISOString().slice(0, 10);
}

export const isPastIsoDate = (isoDate: string, now: Date = new Date()): boolean =>
  Boolean(isoDate) && isoDate < todayIsoDate(now);
