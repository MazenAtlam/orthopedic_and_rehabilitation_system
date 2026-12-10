import React from 'react';
import { useQuery } from '@tanstack/react-query';
import { AlertCircle, ExternalLink, Loader2 } from 'lucide-react';
import { extractApiError } from '../../api/client';
import { imagingApi } from '../../api/endpoints';
import type { Scan } from '../../types';
import { formatDate } from '../../utils/formatters';

interface ViewerFrameProps {
  scan: Scan;
  label?: string;
  heightClass?: string;
}

/**
 * F21: embeds the OHIF viewer for one study. The backend issues a short-lived
 * viewer token (and enforces staff / own-patient access) before any image loads,
 * so this component never talks to Orthanc directly.
 */
export const ViewerFrame: React.FC<ViewerFrameProps> = ({
  scan,
  label,
  heightClass = 'h-[460px]',
}) => {
  const tokenQuery = useQuery({
    queryKey: ['viewer-token', scan.scan_id],
    queryFn: async () => (await imagingApi.getViewerToken(scan.scan_id)).data,
    // The API sets a short-lived HttpOnly viewer cookie (10 min); refresh it while open.
    staleTime: 4 * 60 * 1000,
    refetchInterval: 4 * 60 * 1000,
    retry: false,
  });

  const title = `${scan.modality ?? 'Study'} • ${scan.body_part ?? 'Unspecified region'}`;

  return (
    <div className="bg-slate-950 rounded-xl border border-slate-800 overflow-hidden flex flex-col">
      <div className="flex items-center justify-between gap-2 px-3 py-2 bg-slate-900 text-[11px] font-mono">
        <span className="text-cyan-300 truncate">
          {label ? `${label} — ` : ''}
          {title}
          {scan.study_date ? ` • ${formatDate(scan.study_date)}` : ''}
        </span>
        {tokenQuery.data?.ohif_url && (
          <a
            href={tokenQuery.data.ohif_url}
            target="_blank"
            rel="noreferrer noopener"
            className="flex items-center gap-1 text-slate-300 hover:text-white shrink-0"
          >
            <ExternalLink className="w-3.5 h-3.5" />
            Full screen
          </a>
        )}
      </div>
      <div className={`relative ${heightClass} flex items-center justify-center`}>
        {tokenQuery.isLoading && (
          <span className="flex items-center gap-2 text-xs text-slate-400">
            <Loader2 className="w-4 h-4 animate-spin" />
            Opening viewer...
          </span>
        )}
        {tokenQuery.isError && (
          <div role="alert" className="flex items-start gap-2 text-xs text-rose-300 max-w-sm p-4">
            <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
            <span>{extractApiError(tokenQuery.error, 'The viewer could not be opened.')}</span>
          </div>
        )}
        {tokenQuery.data?.ohif_url && (
          <iframe
            // Keyed by URL: refreshing the cookie-based token must not reload the viewer.
            key={tokenQuery.data.ohif_url}
            title={`DICOM viewer: ${title}`}
            src={tokenQuery.data.ohif_url}
            className="absolute inset-0 w-full h-full border-0 bg-black"
            referrerPolicy="no-referrer"
            allow="fullscreen"
          />
        )}
      </div>
    </div>
  );
};
