import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// The dashboard calls the FastAPI backend through /api (proxied to port 8000 in development).
export default defineConfig({
  plugins: [react()],
  server: { port: 5173, strictPort: true, proxy: { '/api': { target: 'http://127.0.0.1:8000', changeOrigin: true, rewrite: p => p.replace(/^\/api/, '') } } },
})
