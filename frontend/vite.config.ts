import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// https://vitejs.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    port: 3000,
    host: true,
    proxy: {
      '/api': {
        target: 'http://localhost:8001',
        changeOrigin: true,
      },
      '/collections': {
        target: 'http://localhost:8001',
        changeOrigin: true,
      },
      '/conformance': {
        target: 'http://localhost:8001',
        changeOrigin: true,
      },
      '/healthz': {
        target: 'http://localhost:8001',
        changeOrigin: true,
      },
    },
  },
});
