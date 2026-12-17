import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { AxiosResponse } from 'axios';
import { imagingApi } from '../api/endpoints';
import { KeyImagesPanel } from '../features/imaging/KeyImagesPanel';
import type { KeyImage } from '../types';

jest.mock('../api/endpoints', () => ({
  imagingApi: {
    listKeyImages: jest.fn(),
    keyImageBlob: jest.fn(),
    deleteKeyImage: jest.fn(),
  },
}));

const mocked = imagingApi as jest.Mocked<typeof imagingApi>;
const ok = <T,>(data: T) => ({ data, status: 200 }) as AxiosResponse<T>;
const ITEM: KeyImage = {
  key_image_id: 3,
  scan_id: 9,
  record_id: null,
  created_by: 1,
  title: 'Femur length',
  note: 'Axial slice 21',
  created_at: '2026-12-16T10:00:00Z',
  size_bytes: 100,
  image_url: '/api/v1/key-images/3/image',
};

function renderPanel(canManage: boolean) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <KeyImagesPanel scanId={9} canManage={canManage} />
    </QueryClientProvider>,
  );
}

beforeAll(() => {
  URL.createObjectURL = jest.fn(() => 'blob:key-image');
  URL.revokeObjectURL = jest.fn();
});

beforeEach(() => {
  jest.clearAllMocks();
  mocked.keyImageBlob.mockResolvedValue(ok(new Blob(['png'], { type: 'image/png' })));
});

test('patient sees saved annotated images read-only', async () => {
  mocked.listKeyImages.mockResolvedValue(ok([ITEM]));
  renderPanel(false);
  expect(await screen.findByText('Femur length')).toBeInTheDocument();
  expect(screen.getByText('Axial slice 21')).toBeInTheDocument();
  expect(await screen.findByAltText('Femur length')).toHaveAttribute('src', 'blob:key-image');
  expect(screen.queryByRole('button', { name: 'Remove Femur length' })).not.toBeInTheDocument();
});

test('staff can remove an image they saved', async () => {
  mocked.listKeyImages.mockResolvedValue(ok([ITEM]));
  mocked.deleteKeyImage.mockResolvedValue(ok(undefined as never));
  renderPanel(true);
  await userEvent.click(await screen.findByRole('button', { name: 'Remove Femur length' }));
  expect(mocked.deleteKeyImage).toHaveBeenCalledWith(3);
});

test('empty state explains how to save one', async () => {
  mocked.listKeyImages.mockResolvedValue(ok([]));
  renderPanel(true);
  expect(await screen.findByText(/Save annotated image to record/)).toBeInTheDocument();
});
