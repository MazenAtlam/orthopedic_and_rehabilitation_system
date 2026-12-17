import React, { useEffect, useState } from 'react';
import { useMutation } from '@tanstack/react-query';
import { Eye, Loader2 } from 'lucide-react';
import { extractApiError } from '../../api/client';
import { imagingApi } from '../../api/endpoints';

/**
 * Explainable AI (bonus B2.4): occlusion-sensitivity heatmap. Red marks the
 * regions whose hiding most reduced the algorithm's score. Staff only.
 */
export const ExplainPanel: React.FC<{ resultId: number }> = ({ resultId }) => {
  const [url, setUrl] = useState<string | null>(null);
  const explain = useMutation({
    mutationFn: async () => {
      const summary = (await imagingApi.explainCdssResult(resultId)).data;
      const blob = (await imagingApi.explanationBlob(resultId)).data;
      return { summary, url: URL.createObjectURL(blob) };
    },
    onSuccess: (data) => setUrl(data.url),
  });
  useEffect(
    () => () => {
      if (url) URL.revokeObjectURL(url);
    },
    [url],
  );
  const summary = explain.data?.summary;
  return (
    <div className="space-y-2">
      <button
        type="button"
        disabled={explain.isPending}
        onClick={() => explain.mutate()}
        className="w-full flex items-center justify-center gap-1.5 border border-indigo-300 text-indigo-700 hover:bg-indigo-50 disabled:opacity-60 py-2 rounded-lg text-xs font-medium"
      >
        {explain.isPending ? (
          <Loader2 className="w-3.5 h-3.5 animate-spin" />
        ) : (
          <Eye className="w-3.5 h-3.5" />
        )}
        {explain.isPending ? 'Computing heatmap...' : 'Explain this result (heatmap)'}
      </button>
      {explain.error && (
        <p role="alert" className="text-xs text-rose-600">
          {extractApiError(explain.error, 'The explanation could not be computed.')}
        </p>
      )}
      {url && summary && (
        <figure className="space-y-1">
          <img src={url} alt="Occlusion heatmap over the radiograph" className="w-full rounded" />
          <figcaption className="text-[11px] text-slate-500">
            {summary.explained
              ? `Red regions: hiding them lowered the model's evidence most (${summary.grid}×${summary.grid} grid).`
              : 'No finding, so there is nothing to explain.'}{' '}
            The heatmap shows what changed the algorithm’s score. Labels and artefacts can influence
            the result.
          </figcaption>
        </figure>
      )}
    </div>
  );
};
