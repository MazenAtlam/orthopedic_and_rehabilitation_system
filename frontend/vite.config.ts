import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '');
  // Local development: one origin for the app, the API and the viewer, so the
  // HttpOnly viewer cookie reaches /ohif and /dicom-web (Flask's local gateway).
  const backend = env.VITE_DEV_BACKEND || 'http://127.0.0.1:5000';
  const proxy = { target: backend, changeOrigin: false };
  return {
    plugins: [react(), tailwindcss()],
    server: {
      port: 5173,
      proxy: { '/api': proxy, '/ohif': proxy, '/dicom-web': proxy },
    },
  };
});
