import { MyPrescriptions } from '../clinical/PrescriptionDownload';
import React from 'react';
import { useQuery } from '@tanstack/react-query';
import { rehabApi } from '../../api/endpoints';
import { ExerciseCoach } from '../rehab/ExerciseCoach';
import { HeartPulse } from 'lucide-react';
import { useAuthStore } from '../../store/authStore';
import { ClinicalRecordPanel } from './ClinicalRecordPanel';

/** Patient portal view of the personal health record (2.17, 8.3, 8.4). */
export const MyRecordPage: React.FC = () => {
  const patientId = useAuthStore((s) => s.user?.patient_id);
  const plans = useQuery({
    queryKey: ['my-plans', patientId],
    queryFn: async () => (await rehabApi.listPlans({ status: 'active' })).data,
    enabled: Boolean(patientId),
  });
  if (!patientId) {
    return <p className="text-sm text-slate-500">No patient record is linked to this account.</p>;
  }
  return (
    <div className="space-y-5">
      <header className="flex items-center gap-2">
        <HeartPulse className="w-6 h-6 text-blue-600" />
        <div>
          <h1 className="text-xl font-bold text-slate-900">My Health Record</h1>
          <p className="text-xs text-slate-500">
            Allergies and measures you add are marked as patient-reported. Reports appear here once
            they are final.
          </p>
        </div>
      </header>
      {plans.data?.map((plan) => (
        <ExerciseCoach key={plan.plan_id} planId={plan.plan_id} />
      ))}
      <MyPrescriptions patientId={patientId} />
      <ClinicalRecordPanel patientId={patientId} />
    </div>
  );
};
