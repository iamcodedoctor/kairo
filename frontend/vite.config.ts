import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    host: '127.0.0.1',
    port: 5173,

    proxy: {
      '/api/': {
        target: process.env.VITE_EVALUATION === '1' ? 'http://127.0.0.1:8001' : 'http://127.0.0.1:8000',
      },
    },
  },
})
