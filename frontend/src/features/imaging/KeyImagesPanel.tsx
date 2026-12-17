import React, { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Image as ImageIcon, Trash2 } from 'lucide-react';
import { extractApiError } from '../../api/client';
import { imagingApi } from '../../api/endpoints';
import type { KeyImage } from '../../types';
import { formatDateTime } from '../../utils/formatters';

/** Loads one saved PNG with the access token and shows it as an object URL. */
const KeyImageThumb: React.FC<{ item: KeyImage; onOpen: (url: string) => void }> = ({
  item,
  onOpen,
}) => {
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let objectUrl: string | null = null;
    let active = true;
    imagingApi
      .keyImageBlob(item.key_image_id)
      .then((res) => {
        if (!active) return;
        objectUrl = URL.createObjectURL(res.data);
        setUrl(objectUrl);
      })
      .catch(() => active && setFailed(true));
    return () => {
      active = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [item.key_image_id]);

  if (failed) return <p className="text-[11px] text-rose-600">Image could not be loaded.</p>;
  if (!url) return <div className="h-24 rounded bg-slate-100 animate-pulse" />;
  return (
    <button type="button" onClick={() => onOpen(url)} className="block w-full">
      <img
        src={url}
        alt={item.title}
        className="w-full h-24 object-contain rounded bg-black border border-slate-200"
      />
    </button>
  );
};

/**
 * Bonus B2: annotated images (the viewer image with measurements drawn on it)
 * saved into the patient record. Staff save them from the Image lab; patients
 * see their own read-only.
 */
export const KeyImagesPanel: React.FC<{ scanId: number; canManage: boolean }> = ({
  scanId,
  canManage,
}) => {
  const queryClient = useQueryClient();
  const [open, setOpen] = useState<{ url: string; title: string } | null>(null);
  const query = useQuery({
    queryKey: ['key-images', scanId],
    queryFn: async () => (await imagingApi.listKeyImages(scanId)).data,
  });
  const remove = useMutation({
    mutationFn: (id: number) => imagingApi.deleteKeyImage(id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['key-images', scanId] }),
  });
  const items = query.data ?? [];

  return (
    <div
      className="bg-white p-4 rounded-xl border border-slate-200 space-y-2"
      data-testid="key-images"
    >
      <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500 flex items-center gap-1.5">
        <ImageIcon className="w-3.5 h-3.5" />
        Annotated images in record
      </h3>
      {query.isLoading && <p className="text-xs text-slate-400">Loading…</p>}
      {query.isError && (
        <p role="alert" className="text-xs text-rose-600">
          {extractApiError(query.error, 'Could not load the saved images.')}
        </p>
      )}
      {!query.isLoading && !query.isError && items.length === 0 && (
        <p className="text-xs text-slate-500">
          {canManage
            ? 'No annotated image saved yet. Use “Save annotated image to record” in the Image lab.'
            : 'No annotated image has been saved for this study.'}
        </p>
      )}
      <ul className="grid grid-cols-2 gap-2">
        {items.map((item) => (
          <li key={item.key_image_id} className="space-y-1">
            <KeyImageThumb item={item} onOpen={(url) => setOpen({ url, title: item.title })} />
            <p className="text-[11px] font-semibold text-slate-800 leading-tight">{item.title}</p>
            {item.note && <p className="text-[11px] text-slate-600 leading-tight">{item.note}</p>}
            <div className="flex items-center justify-between">
              <span className="text-[10px] text-slate-400">{formatDateTime(item.created_at)}</span>
              {canManage && (
                <button
                  type="button"
                  aria-label={`Remove ${item.title}`}
                  onClick={() => remove.mutate(item.key_image_id)}
                  className="text-slate-400 hover:text-rose-600"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              )}
            </div>
          </li>
        ))}
      </ul>
      {remove.isError && (
        <p role="alert" className="text-xs text-rose-600">
          {extractApiError(remove.error, 'The image could not be removed.')}
        </p>
      )}
      {open && (
        <div
          role="dialog"
          aria-label={open.title}
          className="fixed inset-0 z-50 bg-black/80 flex items-center justify-center p-6"
          onClick={() => setOpen(null)}
        >
          <img src={open.url} alt={open.title} className="max-h-full max-w-full rounded" />
        </div>
      )}
    </div>
  );
};
