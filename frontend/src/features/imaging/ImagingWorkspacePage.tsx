import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { usersApi } from '../../api/endpoints';
import { usePermissions } from '../../hooks/usePermissions';
import { PatientImagingPanel } from './PatientImagingPanel';

/**
 * Imaging & CDSS workspace. Staff pick a patient; patients always see their own
 * studies (the API enforces ownership as well).
 */
export const ImagingWorkspacePage: React.FC = () => {
  const { user, isPatient } = usePermissions();
  const [selectedPatientId, setSelectedPatientId] = useState<number | ''>('');

  const patientsQuery = useQuery({
    queryKey: ['patients'],
    queryFn: async () => (await usersApi.listPatients()).data,
    enabled: !isPatient,
  });

  const patientId = isPatient
    ? (user?.patient_id ?? null)
    : selectedPatientId !== ''
      ? selectedPatientId
      : (patientsQuery.data?.[0]?.patient_id ?? null);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Orthanc DICOM & CDSS</h1>
          <p className="text-sm text-slate-500">
            OHIF viewer, AI fracture / joint analysis with clinician review, and saved measurements
          </p>
        </div>
        {!isPatient && (
          <div className="w-full sm:w-72">
            <label
              htmlFor="imaging-patient"
              className="block text-xs font-medium text-slate-700 mb-1"
            >
              Patient
            </label>
            <select
              id="imaging-patient"
              value={patientId ?? ''}
              onChange={(e) => setSelectedPatientId(Number(e.target.value))}
              className="w-full px-3 py-2 border border-slate-300 rounded-lg text-sm bg-white"
            >
              {(patientsQuery.data ?? []).map((p) => (
                <option key={p.patient_id} value={p.patient_id}>
                  {p.full_name} (#{p.patient_id})
                </option>
              ))}
            </select>
          </div>
        )}
      </div>

      {patientId ? (
        <PatientImagingPanel key={patientId} patientId={patientId} title="Imaging Studies" />
      ) : (
        <p className="text-sm text-slate-500">
          {patientsQuery.isLoading ? 'Loading patients...' : 'No patient selected.'}
        </p>
      )}
    </div>
  );
};
