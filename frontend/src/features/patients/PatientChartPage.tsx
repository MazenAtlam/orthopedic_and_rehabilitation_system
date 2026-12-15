import React from 'react';
import { Link, useParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { AlertCircle, ArrowLeft, UserCircle2 } from 'lucide-react';
import { extractApiError } from '../../api/client';
import { usersApi } from '../../api/endpoints';
import { formatDate } from '../../utils/formatters';
import { PatientImagingPanel } from '../imaging/PatientImagingPanel';
import { ClinicalRecordPanel } from '../record/ClinicalRecordPanel';

function ageFrom(birthDate: string): number | null {
  const born = new Date(`${birthDate}T00:00:00Z`);
  if (Number.isNaN(born.getTime())) return null;
  const now = new Date();
  let age = now.getUTCFullYear() - born.getUTCFullYear();
  const beforeBirthday =
    now.getUTCMonth() < born.getUTCMonth() ||
    (now.getUTCMonth() === born.getUTCMonth() && now.getUTCDate() < born.getUTCDate());
  if (beforeBirthday) age -= 1;
  return age;
}

/** F21: patient profile for clinical staff, with the embedded imaging viewer. */
export const PatientChartPage: React.FC = () => {
  const { patientId } = useParams();
  const id = Number(patientId);
  const validId = Number.isInteger(id) && id > 0;

  const patientQuery = useQuery({
    queryKey: ['patient', id],
    queryFn: async () => (await usersApi.getPatient(id)).data,
    enabled: validId,
  });

  if (!validId) {
    return <p className="text-sm text-rose-600">Invalid patient id.</p>;
  }

  const patient = patientQuery.data;
  const age = patient ? ageFrom(patient.birth_date) : null;

  return (
    <div className="space-y-6">
      <Link
        to="/patients"
        className="inline-flex items-center gap-1 text-xs font-medium text-slate-500 hover:text-slate-800"
      >
        <ArrowLeft className="w-3.5 h-3.5" />
        All patients
      </Link>

      {patientQuery.isError && (
        <div
          role="alert"
          className="flex items-center gap-2 rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-700"
        >
          <AlertCircle className="w-4 h-4 shrink-0" />
          {extractApiError(patientQuery.error, 'Could not load the patient profile.')}
        </div>
      )}

      {patientQuery.isLoading && <p className="text-sm text-slate-500">Loading patient...</p>}

      {patient && (
        <>
          <div className="bg-white rounded-xl border border-slate-200 p-5 flex flex-wrap items-center gap-x-8 gap-y-3">
            <div className="flex items-center gap-3">
              <UserCircle2 className="w-11 h-11 text-blue-600" />
              <div>
                <h1 className="text-xl font-bold text-slate-900">{patient.full_name}</h1>
                <p className="text-xs text-slate-500">Patient #{patient.patient_id}</p>
              </div>
            </div>
            <dl className="flex flex-wrap gap-x-8 gap-y-2 text-sm">
              <div>
                <dt className="text-[11px] uppercase font-semibold text-slate-500">Born</dt>
                <dd className="text-slate-900">
                  {formatDate(patient.birth_date)}
                  {age != null ? ` (${age} y)` : ''}
                </dd>
              </div>
              <div>
                <dt className="text-[11px] uppercase font-semibold text-slate-500">Gender</dt>
                <dd className="text-slate-900 capitalize">{patient.gender}</dd>
              </div>
              <div>
                <dt className="text-[11px] uppercase font-semibold text-slate-500">Phone</dt>
                <dd className="text-slate-900">{patient.phone || '—'}</dd>
              </div>
              <div>
                <dt className="text-[11px] uppercase font-semibold text-slate-500">Emergency</dt>
                <dd className="text-slate-900">{patient.emergency_contact || '—'}</dd>
              </div>
            </dl>
          </div>

          <ClinicalRecordPanel patientId={patient.patient_id} />

          <PatientImagingPanel patientId={patient.patient_id} />
        </>
      )}
    </div>
  );
};
