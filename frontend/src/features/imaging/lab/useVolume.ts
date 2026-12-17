import { useQuery } from '@tanstack/react-query';
import { imagingApi } from '../../../api/endpoints';
import { decodeVolume, type Volume } from './imageMath';

/** Loads a study's voxel grid once (metadata + raw values) for the image lab. */
export function useVolume(scanId: number) {
  return useQuery<Volume>({
    queryKey: ['volume', scanId],
    queryFn: async () => {
      const [meta, raw] = await Promise.all([
        imagingApi.getSeries(scanId),
        imagingApi.getVolume(scanId),
      ]);
      return decodeVolume(meta.data, raw.data);
    },
    staleTime: 10 * 60 * 1000,
    gcTime: 10 * 60 * 1000,
    retry: false,
  });
}
