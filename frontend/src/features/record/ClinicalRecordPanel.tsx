import React, { useState } from 'react';
import { useAuthStore } from '../../store/authStore';
import { DiagnosesTab } from './DiagnosesTab';
import { EncountersTab, NotesTab } from './NotesEncountersTab';
import { OrdersTab } from './OrdersTab';
import { SummaryTab } from './SummaryTab';

type Tab = 'summary' | 'notes' | 'encounters' | 'orders' | 'diagnoses';

/** Patient record tabs, shared by the staff chart and the patient's own record page. */
export const ClinicalRecordPanel: React.FC<{ patientId: number }> = ({ patientId }) => {
  const user = useAuthStore((s) => s.user);
  const isStaff = user?.role === 'staff';
  const canOrder = user?.staff_type === 'doctor' || user?.staff_type === 'physiotherapist';
  const canConfirm = user?.staff_type === 'doctor' || user?.staff_type === 'radiologist';
  const [tab, setTab] = useState<Tab>('summary');
  const tabs: { id: Tab; label: string }[] = [
    { id: 'summary', label: 'Summary' },
    { id: 'notes', label: 'Progress notes' },
    { id: 'encounters', label: 'Encounters' },
    { id: 'orders', label: isStaff ? 'Orders & results' : 'Results & reports' },
    { id: 'diagnoses', label: 'Diagnoses' },
  ];

  return (
    <section className="space-y-4">
      <div
        role="tablist"
        aria-label="Clinical record"
        className="flex flex-wrap gap-1 border-b border-slate-200"
      >
        {tabs.map((t) => (
          <button
            key={t.id}
            role="tab"
            type="button"
            aria-selected={tab === t.id}
            onClick={() => setTab(t.id)}
            className={`px-3 py-2 text-sm font-medium border-b-2 -mb-px ${
              tab === t.id
                ? 'border-blue-600 text-blue-700'
                : 'border-transparent text-slate-500 hover:text-slate-800'
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>
      {tab === 'summary' && <SummaryTab patientId={patientId} isStaff={isStaff} />}
      {tab === 'notes' && <NotesTab patientId={patientId} isStaff={isStaff} />}
      {tab === 'encounters' && <EncountersTab patientId={patientId} isStaff={isStaff} />}
      {tab === 'orders' && <OrdersTab patientId={patientId} canOrder={canOrder} />}
      {tab === 'diagnoses' && (
        <DiagnosesTab patientId={patientId} isStaff={isStaff} canConfirm={canConfirm} />
      )}
    </section>
  );
};
