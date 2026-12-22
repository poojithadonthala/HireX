import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Hosts that serve plain files answer an unknown address with /404.html. A copy of index.html there opens HireX, which
// shows its own "Page Not Found" screen, while the server still sends a real 404 status. See deploy/nginx.conf.
const notFoundPage = {
  name: 'hirex-404-page',
  apply: 'build',
  generateBundle: {
    order: 'post',
    handler(_options, bundle) {
      this.emitFile({ type: 'asset', fileName: '404.html', source: bundle['index.html'].source })
    }
  }
}

export default defineConfig({
  plugins: [react(), notFoundPage],
  server: {
    host: '0.0.0.0',
    allowedHosts: ['.trycloudflare.com'],
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true
      }
    }
  }
})
