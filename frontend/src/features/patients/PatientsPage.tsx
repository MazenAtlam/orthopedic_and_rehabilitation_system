import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { AlertCircle, ChevronRight, Search } from 'lucide-react';
import { extractApiError } from '../../api/client';
import { usersApi } from '../../api/endpoints';
import { formatDate } from '../../utils/formatters';

/** Staff patient directory; each row opens the patient profile (chart + imaging). */
export const PatientsPage: React.FC = () => {
  const [search, setSearch] = useState('');
  const [term, setTerm] = useState('');

  useEffect(() => {
    const handle = setTimeout(() => setTerm(search.trim()), 300);
    return () => clearTimeout(handle);
  }, [search]);

  const patientsQuery = useQuery({
    queryKey: ['patients', term],
    queryFn: async () => (await usersApi.listPatients(term || undefined)).data,
  });

  const patients = patientsQuery.data ?? [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Patients</h1>
          <p className="text-sm text-slate-500">
            Open a patient profile to view imaging and AI results
          </p>
        </div>
        <div className="relative w-full sm:w-72">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="search"
            aria-label="Search patients"
            placeholder="Search by name, phone, or national ID"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="w-full pl-9 pr-3 py-2 border border-slate-300 rounded-lg text-sm"
          />
        </div>
      </div>

      {patientsQuery.isError && (
        <div
          role="alert"
          className="flex items-center gap-2 rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-700"
        >
          <AlertCircle className="w-4 h-4 shrink-0" />
          {extractApiError(patientsQuery.error, 'Could not load patients.')}
        </div>
      )}

      <div className="bg-white rounded-xl border border-slate-200 overflow-hidden">
        <table className="w-full text-left border-collapse">
          <thead>
            <tr className="bg-slate-50 border-b border-slate-200 text-xs font-semibold text-slate-500 uppercase">
              <th className="py-3 px-4">Patient</th>
              <th className="py-3 px-4">Date of Birth</th>
              <th className="py-3 px-4">Gender</th>
              <th className="py-3 px-4">Phone</th>
              <th className="py-3 px-4" />
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 text-sm">
            {patientsQuery.isLoading ? (
              <tr>
                <td colSpan={5} className="py-8 text-center text-slate-500">
                  Loading patients...
                </td>
              </tr>
            ) : patients.length === 0 ? (
              <tr>
                <td colSpan={5} className="py-8 text-center text-slate-500">
                  No patients found.
                </td>
              </tr>
            ) : (
              patients.map((p) => (
                <tr key={p.patient_id} className="hover:bg-slate-50">
                  <td className="py-3 px-4 font-medium text-slate-900">
                    {p.full_name}
                    <span className="ml-1.5 text-xs text-slate-400">#{p.patient_id}</span>
                  </td>
                  <td className="py-3 px-4 text-slate-600">{formatDate(p.birth_date)}</td>
                  <td className="py-3 px-4 text-slate-600 capitalize">{p.gender}</td>
                  <td className="py-3 px-4 text-slate-600">{p.phone || '—'}</td>
                  <td className="py-3 px-4 text-right">
                    <Link
                      to={`/patients/${p.patient_id}`}
                      aria-label={`Open profile of ${p.full_name}`}
                      className="inline-flex items-center gap-1 text-xs font-medium text-blue-600 hover:underline"
                    >
                      Open profile
                      <ChevronRight className="w-3.5 h-3.5" />
                    </Link>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
};
