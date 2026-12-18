import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig(({ mode }) => ({
  plugins: [react(), tailwindcss()],
  // `vite build --mode static` makes the read-only online demo (see scripts/deploy_static.sh).
  build: { outDir: mode === 'static' ? 'dist-static' : 'dist' },
  server: { proxy: { '/api': 'http://127.0.0.1:8200' } },
}))
