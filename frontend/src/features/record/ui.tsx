import React from 'react';
import { AlertCircle } from 'lucide-react';
import { extractApiError } from '../../api/client';

export const Card: React.FC<{
  title: string;
  action?: React.ReactNode;
  children: React.ReactNode;
}> = ({ title, action, children }) => (
  <section className="bg-white rounded-xl border border-slate-200 p-4 space-y-3">
    <div className="flex items-center justify-between gap-2">
      <h3 className="text-sm font-semibold text-slate-900">{title}</h3>
      {action}
    </div>
    {children}
  </section>
);

const TONES = {
  slate: 'bg-slate-100 text-slate-700',
  blue: 'bg-blue-100 text-blue-700',
  green: 'bg-emerald-100 text-emerald-700',
  amber: 'bg-amber-100 text-amber-800',
  red: 'bg-rose-100 text-rose-700',
} as const;

export const Badge: React.FC<{ tone?: keyof typeof TONES; children: React.ReactNode }> = ({
  tone = 'slate',
  children,
}) => (
  <span
    className={`inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-medium ${TONES[tone]}`}
  >
    {children}
  </span>
);

export const ErrorNote: React.FC<{ error: unknown; fallback?: string }> = ({
  error,
  fallback = 'Something went wrong.',
}) =>
  error ? (
    <p role="alert" className="flex items-center gap-1.5 text-xs text-rose-600">
      <AlertCircle className="w-3.5 h-3.5 shrink-0" />
      {extractApiError(error, fallback)}
    </p>
  ) : null;

export const Empty: React.FC<{ children: React.ReactNode }> = ({ children }) => (
  <p className="text-xs text-slate-500">{children}</p>
);

export const inputClass =
  'w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500';
export const buttonClass =
  'inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-50';
export const ghostButtonClass =
  'inline-flex items-center gap-1.5 rounded-lg border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50';

/** Small SVG trend line for pain and range-of-motion measures (3.11). */
export const TrendChart: React.FC<{
  points: { at: string; value: number }[];
  min: number;
  max: number;
  unit: string;
  label: string;
}> = ({ points, min, max, unit, label }) => {
  if (points.length === 0) return <Empty>No {label.toLowerCase()} recorded yet.</Empty>;
  const width = 320;
  const height = 90;
  const x = (i: number) =>
    points.length === 1 ? width / 2 : 16 + (i * (width - 32)) / (points.length - 1);
  const y = (v: number) => height - 12 - ((v - min) / (max - min || 1)) * (height - 24);
  const path = points.map((p, i) => `${i ? 'L' : 'M'}${x(i)},${y(p.value)}`).join(' ');
  const last = points[points.length - 1];
  return (
    <figure className="space-y-1">
      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="w-full max-w-sm"
        role="img"
        aria-label={`${label} trend, latest ${last.value} ${unit}`}
      >
        <line x1="0" x2={width} y1={height - 12} y2={height - 12} stroke="#e2e8f0" />
        <path d={path} fill="none" stroke="#2563eb" strokeWidth="2" />
        {points.map((p, i) => (
          <circle key={p.at + i} cx={x(i)} cy={y(p.value)} r="3" fill="#2563eb">
            <title>{`${new Date(p.at).toLocaleDateString()}: ${p.value} ${unit}`}</title>
          </circle>
        ))}
      </svg>
      <figcaption className="text-[11px] text-slate-500">
        {label}: latest {last.value} {unit} ({points.length} readings)
      </figcaption>
    </figure>
  );
};
