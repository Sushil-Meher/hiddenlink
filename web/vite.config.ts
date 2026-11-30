import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// The API serves web/dist in production. In development, API calls are passed to the local server.
export default defineConfig({
  plugins: [react()],
  server: { port: 5173, proxy: { '/api': 'http://localhost:8000' } },
  build: { sourcemap: false, chunkSizeWarningLimit: 700, assetsInlineLimit: 0 },
})
