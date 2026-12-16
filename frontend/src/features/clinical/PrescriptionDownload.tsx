import React from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { clinicalApi } from '../../api/endpoints';
import { ErrorNote } from '../record/ui';

export const PrescriptionDownload: React.FC<{ id: number }> = ({ id }) => {
  const download = useMutation({
    mutationFn: async () => {
      const { data } = await clinicalApi.prescriptionPdf(id);
      const url = URL.createObjectURL(data);
      const link = document.createElement('a');
      link.href = url;
      link.download = `prescription-${id}.pdf`;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 2000);
    },
  });
  return (
    <div>
      <button
        type="button"
        disabled={download.isPending}
        className="text-sm font-medium text-blue-700 underline"
        onClick={() => download.mutate()}
      >
        {download.isPending ? 'Preparing PDF…' : 'Download PDF'}
      </button>
      <ErrorNote error={download.error} fallback="Could not download this prescription." />
    </div>
  );
};

export const MyPrescriptions: React.FC<{ patientId: number }> = ({ patientId }) => {
  const list = useQuery({
    queryKey: ['my-prescriptions', patientId],
    queryFn: async () => (await clinicalApi.getPatientPrescriptions(patientId)).data,
  });
  return (
    <section
      className="space-y-3 rounded-xl border border-slate-200 bg-white p-4"
      aria-label="My prescriptions"
    >
      <h2 className="text-lg font-semibold">My prescriptions</h2>
      <ErrorNote error={list.error} />
      {list.isPending && <p role="status">Loading prescriptions…</p>}
      {list.data?.length === 0 && <p>No prescriptions recorded.</p>}
      {list.data?.map((rx) => (
        <article
          key={rx.prescription_id}
          className="flex justify-between gap-4 border-t pt-3 text-sm"
        >
          <div>
            <p className="font-medium">{rx.medication}</p>
            <p>{[rx.dose, rx.frequency, rx.duration].filter(Boolean).join(' · ')}</p>
          </div>
          <PrescriptionDownload id={rx.prescription_id} />
        </article>
      ))}
    </section>
  );
};
