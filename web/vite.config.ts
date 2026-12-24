import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// During development the page runs on :5173 and forwards /api calls to the
// FastAPI server on :8000 (start it with `uvicorn api.main:app --reload`).
export default defineConfig({
  plugins: [react()],
  worker: { format: 'es' },
  server: {
    fs: { allow: ['..'] }, // input_limits.json is shared with the engine
    proxy: {
      '/api': 'http://localhost:8000',
    },
  },
})
