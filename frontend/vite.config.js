import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': {
        target: 'http://localhost:8000',
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api/, ''),
        configure: (proxy) => {
          proxy.on('error', (err, req, res) => {
            const msg = '后端未启动。请在项目根目录运行: source .venv/bin/activate && PYTHONPATH=. uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000'
            if (res && typeof res.writeHead === 'function' && !res.headersSent) {
              try {
                res.writeHead(503, { 'Content-Type': 'application/json' })
                res.end(JSON.stringify({ detail: msg }))
              } catch (_) {}
            }
            if (err?.code !== 'ECONNREFUSED') {
              console.error('[vite proxy]', err?.message || err)
            }
          })
        },
      },
    },
  },
})
