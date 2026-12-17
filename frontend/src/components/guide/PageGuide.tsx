import React, { useState } from 'react';
import { useLocation } from 'react-router-dom';
import { ChevronDown, ChevronUp, Lightbulb } from 'lucide-react';
import { useAuthStore } from '../../store/authStore';
import { guideFor } from './guides';

const seenKey = (path: string) =>
  `ortho-guide-seen:${path.startsWith('/patients/') ? '/patients/' : path}`;

function firstVisit(path: string): boolean {
  try {
    return localStorage.getItem(seenKey(path)) === null;
  } catch {
    return false;
  }
}

/**
 * "How to use this page" box shown above every page. It opens by itself the
 * first time a page is visited and stays folded afterwards; one click reopens it.
 */
export const PageGuide: React.FC = () => {
  const { pathname } = useLocation();
  const user = useAuthStore((s) => s.user);
  const guide = guideFor(pathname, user?.role, user?.staff_type);
  if (!guide) return null;
  // Keyed by path so each page remembers its own open/closed state.
  return <GuideBox key={pathname} path={pathname} guide={guide} />;
};

const GuideBox: React.FC<{ path: string; guide: NonNullable<ReturnType<typeof guideFor>> }> = ({
  path,
  guide,
}) => {
  const [open, setOpen] = useState(() => firstVisit(path));

  const toggle = () => {
    try {
      localStorage.setItem(seenKey(path), '1');
    } catch {
      // private mode: the box simply opens again next time
    }
    setOpen((o) => !o);
  };

  return (
    <section
      aria-label="How to use this page"
      className="mb-4 rounded-xl border border-sky-200 bg-sky-50 text-sm text-slate-700"
    >
      <button
        type="button"
        onClick={toggle}
        aria-expanded={open}
        className="flex w-full items-center gap-2 px-4 py-2.5 text-left"
      >
        <Lightbulb className="h-4 w-4 shrink-0 text-sky-600" aria-hidden="true" />
        <span className="font-semibold text-sky-900">How to use this page</span>
        <span className="hidden truncate text-xs text-slate-600 sm:inline">· {guide.purpose}</span>
        <span className="ml-auto flex shrink-0 items-center gap-1 text-xs font-medium text-sky-700">
          {open ? 'Hide' : 'Show steps'}
          {open ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
        </span>
      </button>
      {open && (
        <div className="space-y-2 border-t border-sky-200 px-4 pb-3 pt-2">
          <p className="sm:hidden">{guide.purpose}</p>
          <ol className="list-decimal space-y-1 pl-5">
            {guide.steps.map((step) => (
              <li key={step}>{step}</li>
            ))}
          </ol>
          {guide.tryIt && (
            <p className="rounded-lg bg-white/70 px-3 py-2 text-xs text-slate-700">
              <span className="font-semibold text-sky-800">Try it: </span>
              {guide.tryIt}
            </p>
          )}
        </div>
      )}
    </section>
  );
};
