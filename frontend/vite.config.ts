/// <reference types="vitest/config" />
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

const backend = 'http://127.0.0.1:8787'

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: { '/api': backend, '/hooks': backend },
  },
  build: { chunkSizeWarningLimit: 1500 },
  test: { environment: 'jsdom', globals: true },
})
