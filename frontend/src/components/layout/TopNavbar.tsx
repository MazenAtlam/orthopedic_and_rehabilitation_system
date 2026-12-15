import React from 'react';
import { Link } from 'react-router-dom';
import { Contrast, Type } from 'lucide-react';
import { useAuthStore } from '../../store/authStore';
import { useA11yStore } from '../../store/a11yStore';
import { useLiveUpdates } from '../../api/liveUpdates';

export const TopNavbar: React.FC = () => {
  const user = useAuthStore((s) => s.user);
  const a11y = useA11yStore();
  const live = useLiveUpdates();
  const toggle = (on: boolean) =>
    `rounded-lg p-2 border ${on ? 'bg-blue-600 text-white border-blue-600' : 'border-slate-200 text-slate-600 hover:bg-slate-50'}`;

  return (
    <header className="h-16 bg-white border-b border-slate-200 px-6 flex items-center justify-between">
      <div className="flex items-center gap-3">
        <span className="text-xs font-semibold uppercase px-2.5 py-1 rounded-full bg-blue-50 text-blue-700 border border-blue-200">
          {user?.role}
        </span>
        {user?.staff_type && (
          <span className="text-xs capitalize text-slate-600 font-medium">{user.staff_type}</span>
        )}
        {user?.specialty && <span className="text-xs text-slate-500">• {user.specialty}</span>}
      </div>

      <div className="flex items-center gap-3">
        <span
          className={`flex items-center gap-1 text-xs ${live ? 'text-emerald-700' : 'text-slate-400'}`}
          title={live ? 'Live updates on' : 'Live updates reconnecting'}
        >
          <span
            aria-hidden
            className={`h-2 w-2 rounded-full ${live ? 'bg-emerald-500' : 'bg-slate-300'}`}
          />
          {live ? 'Live' : 'Offline'}
        </span>
        <div className="flex gap-1" role="group" aria-label="Accessibility mode">
          <button
            type="button"
            className={toggle(a11y.largeText)}
            aria-pressed={a11y.largeText}
            title="Large text"
            onClick={a11y.toggleLargeText}
          >
            <Type className="h-4 w-4" aria-hidden />
            <span className="sr-only">Large text</span>
          </button>
          <button
            type="button"
            className={toggle(a11y.highContrast)}
            aria-pressed={a11y.highContrast}
            title="High contrast"
            onClick={a11y.toggleHighContrast}
          >
            <Contrast className="h-4 w-4" aria-hidden />
            <span className="sr-only">High contrast</span>
          </button>
        </div>
        <Link
          to="/profile"
          title="View and edit your profile"
          className="text-right rounded-lg px-2 py-1 hover:bg-slate-50"
        >
          <p className="text-sm font-medium text-slate-900">{user?.full_name || user?.email}</p>
          <p className="text-xs text-slate-500">{user?.email}</p>
        </Link>
      </div>
    </header>
  );
};
