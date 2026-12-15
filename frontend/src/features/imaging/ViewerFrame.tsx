import React from 'react';
import { useQuery } from '@tanstack/react-query';
import { AlertCircle, ExternalLink, Loader2 } from 'lucide-react';
import { extractApiError } from '../../api/client';
import { imagingApi } from '../../api/endpoints';
import type { Scan } from '../../types';
import { formatDate } from '../../utils/formatters';

/**
 * OHIF hanging protocols (M3): basic stack, MPR (three planes), 3D volume
 * rendering and a four-up layout. They need a volumetric series; for a single
 * radiograph OHIF falls back to the basic layout.
 */
export const OHIF_MODES = {
  basic: { label: 'Basic', protocol: null },
  mpr: { label: 'MPR', protocol: 'mpr' },
  volume3d: { label: '3D', protocol: 'primary3D' },
  fourUp: { label: '4-up', protocol: 'fourUp' },
} as const;

function withMode(url: string, mode: keyof typeof OHIF_MODES): string {
  const protocol = OHIF_MODES[mode].protocol;
  return protocol ? `${url}${url.includes('?') ? '&' : '?'}hangingProtocolId=${protocol}` : url;
}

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

  const [mode, setMode] = React.useState<keyof typeof OHIF_MODES>('basic');
  const title = `${scan.modality ?? 'Study'} • ${scan.body_part ?? 'Unspecified region'}`;
  const src = tokenQuery.data?.ohif_url ? withMode(tokenQuery.data.ohif_url, mode) : null;

  return (
    <div className="bg-slate-950 rounded-xl border border-slate-800 overflow-hidden flex flex-col">
      <div className="flex items-center justify-between gap-2 px-3 py-2 bg-slate-900 text-[11px] font-mono">
        <span className="text-cyan-300 truncate">
          {label ? `${label} — ` : ''}
          {title}
          {scan.study_date ? ` • ${formatDate(scan.study_date)}` : ''}
        </span>
        {src && (
          <span className="flex items-center gap-2 shrink-0">
            <select
              aria-label="OHIF layout"
              value={mode}
              onChange={(e) => setMode(e.target.value as keyof typeof OHIF_MODES)}
              className="bg-slate-800 text-slate-200 border border-slate-700 rounded px-1.5 py-0.5"
            >
              {Object.entries(OHIF_MODES).map(([id, m]) => (
                <option key={id} value={id}>
                  {m.label}
                </option>
              ))}
            </select>
            <a
              href={src}
              target="_blank"
              rel="noreferrer noopener"
              className="flex items-center gap-1 text-slate-300 hover:text-white shrink-0"
            >
              <ExternalLink className="w-3.5 h-3.5" />
              Full screen
            </a>
          </span>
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
        {src && (
          <iframe
            // Keyed by URL: refreshing the cookie-based token must not reload the viewer.
            key={src}
            title={`DICOM viewer: ${title}`}
            src={src}
            className="absolute inset-0 w-full h-full border-0 bg-black"
            referrerPolicy="no-referrer"
            allow="fullscreen"
          />
        )}
      </div>
    </div>
  );
};

/**
 * SB3 in OHIF: both studies in one OHIF window. Each ViewerFrame above has
 * already set its own viewer cookie, and the gateway accepts the union of them.
 */
export const OhifCompareLink: React.FC<{ primary: Scan; secondary: Scan }> = ({
  primary,
  secondary,
}) => {
  const tokenQuery = useQuery({
    queryKey: ['viewer-token', primary.scan_id],
    queryFn: async () => (await imagingApi.getViewerToken(primary.scan_id)).data,
    staleTime: 4 * 60 * 1000,
    retry: false,
  });
  const base = tokenQuery.data?.ohif_url.split('?')[0];
  if (!base) return null;
  const href = `${base}?StudyInstanceUIDs=${encodeURIComponent(primary.study_uid)},${encodeURIComponent(secondary.study_uid)}`;
  return (
    <a
      href={href}
      target="_blank"
      rel="noreferrer"
      className="inline-flex items-center gap-1 text-xs text-blue-700 hover:underline"
    >
      <ExternalLink className="w-3.5 h-3.5" />
      Open both studies in one OHIF window
    </a>
  );
};
