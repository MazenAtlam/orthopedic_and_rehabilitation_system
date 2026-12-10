import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { UploadCloud } from 'lucide-react';
import { extractApiError } from '../../api/client';
import { clinicalApi, imagingApi } from '../../api/endpoints';
import type { Scan } from '../../types';
import { formatDate } from '../../utils/formatters';

interface ScanUploadFormProps {
  patientId: number;
  onUploaded: (scan: Scan) => void;
  onCancel: () => void;
}

const MAX_DICOM_BYTES = 200 * 1024 * 1024; // matches nginx client_max_body_size

/** F16 screen: staff upload a DICOM file to Orthanc through the backend. */
export const ScanUploadForm: React.FC<ScanUploadFormProps> = ({
  patientId,
  onUploaded,
  onCancel,
}) => {
  const queryClient = useQueryClient();
  const [files, setFiles] = useState<File[]>([]);
  const [recordId, setRecordId] = useState<number | ''>('');
  const [error, setError] = useState<string | null>(null);

  const recordsQuery = useQuery({
    queryKey: ['records', patientId],
    queryFn: async () => (await clinicalApi.getPatientRecords(patientId)).data,
  });

  const uploadMutation = useMutation({
    mutationFn: (formData: FormData) => imagingApi.uploadScan(formData),
    onSuccess: (response) => {
      queryClient.invalidateQueries({ queryKey: ['scans', patientId] });
      onUploaded(response.data);
    },
    onError: (err) => setError(extractApiError(err, 'The DICOM upload failed.')),
  });

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (files.length === 0) {
      setError('Choose one or more DICOM files of one study.');
      return;
    }
    const totalBytes = files.reduce((sum, item) => sum + item.size, 0);
    if (totalBytes > MAX_DICOM_BYTES) {
      setError('The selected files are larger than the 200 MB upload limit.');
      return;
    }
    const formData = new FormData();
    files.forEach((item) => formData.append('file', item));
    formData.append('patient_id', String(patientId));
    if (recordId !== '') formData.append('record_id', String(recordId));
    uploadMutation.mutate(formData);
  };

  return (
    <form
      onSubmit={handleSubmit}
      aria-label="Upload DICOM study"
      className="bg-white p-4 rounded-xl border border-blue-200 space-y-3"
    >
      <h3 className="text-sm font-semibold text-slate-900 flex items-center gap-2">
        <UploadCloud className="w-4 h-4 text-blue-600" />
        Upload DICOM Study
      </h3>
      <div className="grid sm:grid-cols-2 gap-3">
        <div>
          <label htmlFor="scan-file" className="block text-xs font-medium text-slate-700 mb-1">
            DICOM files (.dcm, one study; select all slices of a CT/MRI series)
          </label>
          <input
            id="scan-file"
            type="file"
            multiple
            accept=".dcm,application/dicom"
            onChange={(e) => setFiles(Array.from(e.target.files ?? []))}
            className="block w-full text-xs text-slate-600 file:mr-3 file:px-3 file:py-1.5 file:rounded-lg file:border-0 file:bg-blue-50 file:text-blue-700"
          />
        </div>
        <div>
          <label htmlFor="scan-record" className="block text-xs font-medium text-slate-700 mb-1">
            Link to visit (optional)
          </label>
          <select
            id="scan-record"
            value={recordId}
            onChange={(e) => setRecordId(e.target.value ? Number(e.target.value) : '')}
            className="w-full px-3 py-2 border border-slate-300 rounded-lg text-xs bg-white"
          >
            <option value="">No linked visit</option>
            {(recordsQuery.data ?? []).map((record) => (
              <option key={record.record_id} value={record.record_id}>
                {formatDate(record.visit_date)} —{' '}
                {record.diagnosis || record.chief_complaint || 'Visit'}
              </option>
            ))}
          </select>
        </div>
      </div>
      {files.length > 0 && (
        <p className="text-[11px] text-slate-500">
          {files.length} file{files.length === 1 ? '' : 's'} selected
        </p>
      )}
      {error && (
        <p role="alert" className="text-xs text-rose-600">
          {error}
        </p>
      )}
      <div className="flex justify-end gap-2">
        <button
          type="button"
          onClick={onCancel}
          className="px-3 py-1.5 text-xs text-slate-600 hover:bg-slate-100 rounded-lg"
        >
          Cancel
        </button>
        <button
          type="submit"
          disabled={uploadMutation.isPending}
          className="px-3 py-1.5 text-xs bg-blue-600 text-white rounded-lg hover:bg-blue-700 disabled:opacity-60"
        >
          {uploadMutation.isPending ? 'Uploading...' : 'Upload to PACS'}
        </button>
      </div>
    </form>
  );
};
