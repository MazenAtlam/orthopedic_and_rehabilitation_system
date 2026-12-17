import React, { useState } from 'react';
import axios from 'axios';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertCircle, BrainCircuit, CheckCircle2, Loader2, Play, XCircle } from 'lucide-react';
import { extractApiError } from '../../api/client';
import { imagingApi } from '../../api/endpoints';
import type { CdssResult } from '../../types';
import { formatDateTime } from '../../utils/formatters';
import { DetectionOverlay } from './DetectionOverlay';
import { ExplainPanel } from './ExplainPanel';

interface CdssResultPanelProps {
  scanId: number;
  canReview: boolean;
}

const STATUS_STYLES: Record<CdssResult['review_status'], string> = {
  pending: 'bg-amber-50 text-amber-700 border-amber-200',
  accepted: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  rejected: 'bg-rose-50 text-rose-700 border-rose-200',
};

const isNotFound = (err: unknown) => axios.isAxiosError(err) && err.response?.status === 404;
const isConflict = (err: unknown) => axios.isAxiosError(err) && err.response?.status === 409;

/** Shown next to every AI result (plan section 6). */
export const CDSS_DISCLAIMER = 'AI-assisted result, requires clinician review.';

/**
 * F24: shows the AI (CDSS) result for one scan. Clinical staff can start an
 * analysis and accept or reject a pending result; patients only ever see a
 * result after a clinician accepted it (the API filters, and the UI guards too).
 */
export const CdssResultPanel: React.FC<CdssResultPanelProps> = ({ scanId, canReview }) => {
  const queryClient = useQueryClient();
  const queryKey = ['cdss-result', scanId];
  const [showBoxes, setShowBoxes] = useState(true);

  const resultQuery = useQuery({
    queryKey,
    queryFn: async () => {
      try {
        return (await imagingApi.getCdssResult(scanId)).data;
      } catch (err) {
        if (isNotFound(err)) return null;
        throw err;
      }
    },
    retry: false,
  });

  const analyzeMutation = useMutation({
    mutationFn: () => imagingApi.analyzeScan(scanId),
    onSuccess: (response) => queryClient.setQueryData(queryKey, response.data),
  });

  const reviewMutation = useMutation({
    mutationFn: ({ resultId, decision }: { resultId: number; decision: 'accepted' | 'rejected' }) =>
      imagingApi.reviewCdssResult(resultId, decision),
    onSuccess: (response) => {
      queryClient.setQueryData(queryKey, response.data);
      queryClient.invalidateQueries({ queryKey: ['fhir', 'DiagnosticReport'] });
      // Accepting copies the AI boxes into the study's annotations.
      queryClient.invalidateQueries({ queryKey: ['annotations', scanId] });
    },
    onError: (err) => {
      // 409: someone else reviewed it first (D14). Show the current status.
      if (isConflict(err)) queryClient.invalidateQueries({ queryKey });
    },
  });

  const raw = resultQuery.data ?? null;
  // Defence in depth: never show unreviewed AI output to non-clinical users.
  const result = raw && (canReview || raw.review_status === 'accepted') ? raw : null;
  const isRules = result?.model_version.startsWith('ortho-rules-');
  const probability = fractureProbability(result);
  const mutationError = analyzeMutation.error || reviewMutation.error;

  return (
    <div className="bg-white p-4 rounded-xl border border-slate-200 space-y-3">
      <div className="flex items-center justify-between gap-2">
        <h3 className="text-xs font-bold uppercase tracking-wider text-indigo-600 flex items-center gap-1.5">
          <BrainCircuit className="w-4 h-4" />
          Imaging Decision Support
        </h3>
        {result && (
          <span
            className={`text-[11px] font-semibold uppercase px-2 py-0.5 rounded-full border ${
              STATUS_STYLES[result.review_status]
            }`}
          >
            {result.review_status}
          </span>
        )}
      </div>

      {resultQuery.isLoading && (
        <p className="flex items-center gap-2 text-xs text-slate-500">
          <Loader2 className="w-3.5 h-3.5 animate-spin" />
          Loading analysis...
        </p>
      )}

      {resultQuery.isError && (
        <p role="alert" className="text-xs text-rose-600">
          {extractApiError(resultQuery.error, 'Could not load the analysis.')}
        </p>
      )}

      {!resultQuery.isLoading && !resultQuery.isError && !result && (
        <p className="text-xs text-slate-500">
          {canReview
            ? 'No analysis has been run for this study yet.'
            : 'No clinician-reviewed result is available for this study yet.'}
        </p>
      )}

      {/* C3: one row. Annotated image on the left, finding and review on the right. */}
      <div className={result ? 'grid md:grid-cols-2 gap-4 items-start' : ''}>
        {result && (
          <DetectionOverlay
            resultId={result.result_id}
            detections={result.detections ?? []}
            showBoxes={showBoxes}
            onToggleBoxes={
              (result.detections ?? []).length > 0 ? () => setShowBoxes((v) => !v) : undefined
            }
          />
        )}
        <div className="space-y-3" data-testid="cdss-finding-column">
          {result && (
            <div className="space-y-2.5">
              <p className="text-[11px] font-semibold text-amber-700" data-testid="cdss-disclaimer">
                {isRules ? 'Educational image rules. Clinician review required.' : CDSS_DISCLAIMER}
              </p>
              <div>
                <p className="text-[11px] uppercase font-semibold text-slate-500">Finding</p>
                <p className="text-sm font-semibold text-slate-900">
                  {result.finding || 'No finding'}
                </p>
                {probability !== null && (
                  <div className="mt-2" data-testid="cdss-probability">
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-medium text-slate-600">Fracture probability</span>
                      <span
                        className={`font-bold ${
                          probability >= 50 ? 'text-rose-600' : 'text-emerald-600'
                        }`}
                      >
                        {probability}%
                      </span>
                    </div>
                    <div className="mt-1 h-2 rounded-full bg-slate-100 overflow-hidden">
                      <div
                        className={`h-full ${probability >= 50 ? 'bg-rose-500' : 'bg-emerald-500'}`}
                        style={{ width: `${probability}%` }}
                      />
                    </div>
                  </div>
                )}
                {(result.detections ?? []).length > 0 && (
                  <p className="text-xs text-slate-600 mt-0.5">
                    {(result.detections ?? []).length} region
                    {(result.detections ?? []).length === 1 ? '' : 's'} marked on the image
                  </p>
                )}
              </div>
              {result.report_text && (
                <p className="text-xs text-slate-700 whitespace-pre-line bg-slate-50 border border-slate-200 rounded-lg p-2.5">
                  {result.report_text}
                </p>
              )}
              <p className="text-[11px] text-slate-400">
                Version {result.model_version} • {formatDateTime(result.created_at)}
              </p>
            </div>
          )}

          {mutationError && (
            <div role="alert" className="flex items-start gap-1.5 text-xs text-rose-600">
              <AlertCircle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
              {extractApiError(mutationError, 'The analysis action failed.')}
            </div>
          )}

          {canReview && result?.review_status === 'pending' && (
            <div className="grid grid-cols-2 gap-2">
              <button
                type="button"
                disabled={reviewMutation.isPending}
                onClick={() =>
                  reviewMutation.mutate({ resultId: result.result_id, decision: 'accepted' })
                }
                className="flex items-center justify-center gap-1.5 bg-emerald-600 hover:bg-emerald-700 disabled:opacity-60 text-white py-2 rounded-lg text-xs font-medium"
              >
                <CheckCircle2 className="w-3.5 h-3.5" />
                Accept
              </button>
              <button
                type="button"
                disabled={reviewMutation.isPending}
                onClick={() =>
                  reviewMutation.mutate({ resultId: result.result_id, decision: 'rejected' })
                }
                className="flex items-center justify-center gap-1.5 bg-rose-600 hover:bg-rose-700 disabled:opacity-60 text-white py-2 rounded-lg text-xs font-medium"
              >
                <XCircle className="w-3.5 h-3.5" />
                Reject
              </button>
            </div>
          )}

          {canReview && result && <ExplainPanel resultId={result.result_id} />}

          {canReview && (!raw || raw.review_status === 'rejected') && !resultQuery.isLoading && (
            <button
              type="button"
              disabled={analyzeMutation.isPending}
              onClick={() => analyzeMutation.mutate()}
              className="w-full flex items-center justify-center gap-1.5 bg-indigo-600 hover:bg-indigo-700 disabled:opacity-60 text-white py-2 rounded-lg text-xs font-medium"
            >
              {analyzeMutation.isPending ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
              ) : (
                <Play className="w-3.5 h-3.5" />
              )}
              {analyzeMutation.isPending
                ? 'Analyzing...'
                : raw
                  ? 'Re-run Analysis'
                  : 'Run Analysis'}
            </button>
          )}

          <p className="text-[10px] leading-snug text-slate-400">
            Image analysis supports clinical review. A clinician must review every result before it
            is shared with the patient.
          </p>
        </div>
      </div>
    </div>
  );
};

/** Study-level fracture probability (0-100) from the report, else the top box. */
function fractureProbability(result: CdssResult | null): number | null {
  if (!result) return null;
  const match = /Fracture probability: (\d+)%/.exec(result.report_text ?? '');
  if (match) return Math.min(100, Number(match[1]));
  if (typeof result.confidence === 'number') return Math.round(result.confidence * 100);
  return null;
}
