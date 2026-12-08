import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// The browser must see one origin (session cookie + CSRF Origin check), so /api is proxied to the backend both in
// dev (`vite`, :5173) and when serving the production build (`vite preview`, :4173, used for the public demo tunnel).
// Run the backend with DR_ORIGIN set to whatever origin the browser uses.
const api = { '/api': { target: 'http://127.0.0.1:8000', changeOrigin: false } }

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: { port: 5173, proxy: api },
  preview: {
    port: 4173,
    strictPort: true,
    proxy: api,
    // Cloudflare quick-tunnel hostnames. Vite rejects unknown Host headers otherwise.
    allowedHosts: ['.trycloudflare.com'],
  },
})
