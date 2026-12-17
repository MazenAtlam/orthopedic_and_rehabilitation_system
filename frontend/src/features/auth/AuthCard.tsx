import React from 'react';
import { Link } from 'react-router-dom';
import { Activity, AlertCircle, CheckCircle2, Mail } from 'lucide-react';
import { SHOW_DEV_MAILBOX } from '../../api/env';

/** Shared frame for the sign-in, registration and account-email pages. */
export const AuthCard: React.FC<{
  title: string;
  subtitle: string;
  icon?: React.ReactNode;
  children: React.ReactNode;
}> = ({ title, subtitle, icon, children }) => (
  <div className="min-h-screen bg-slate-50 flex items-center justify-center p-4">
    <div className="max-w-md w-full bg-white rounded-2xl shadow-sm border border-slate-200 p-8">
      <div className="flex items-center gap-3 mb-6">
        <div className="p-2.5 bg-blue-600 rounded-xl text-white">
          {icon ?? <Activity className="w-6 h-6" />}
        </div>
        <div>
          <h1 className="text-xl font-bold text-slate-900">{title}</h1>
          <p className="text-xs text-slate-500">{subtitle}</p>
        </div>
      </div>
      {children}
    </div>
  </div>
);

export const ErrorAlert: React.FC<{ message: string | null }> = ({ message }) =>
  message ? (
    <div
      role="alert"
      className="mb-4 flex items-start gap-2 rounded-lg border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs text-rose-700"
    >
      <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
      <span>{message}</span>
    </div>
  ) : null;

export const SuccessAlert: React.FC<{ message: string | null; children?: React.ReactNode }> = ({
  message,
  children,
}) =>
  message ? (
    <div
      role="status"
      className="mb-4 flex items-start gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-3.5 py-2.5 text-xs text-emerald-700"
    >
      <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5" />
      <div className="space-y-1">
        <span>{message}</span>
        {children}
      </div>
    </div>
  ) : null;

/** In development the emails are shown in the in-app mailbox instead of a real inbox. */
export const DevMailboxHint: React.FC = () =>
  SHOW_DEV_MAILBOX ? (
    <p className="text-[11px] text-slate-500 flex items-center gap-1.5">
      <Mail className="w-3.5 h-3.5" />
      No mail server configured?{' '}
      <Link to="/dev/mailbox" className="text-blue-600 font-medium hover:underline">
        Open the development mailbox
      </Link>
    </p>
  ) : null;
