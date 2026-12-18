import fs from 'node:fs';
import path from 'node:path';
import { defineConfig, type Plugin } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

const backendHttpTarget = process.env.VITE_PROXY_TARGET || 'http://localhost:8000';
const backendWsTarget = backendHttpTarget.replace(/^http/i, 'ws');

/**
 * Vite dev server blocks dynamic `import('/public-dir/file.mjs?import')` by returning 500.
 * ONNX Runtime Web dynamically imports its WASM factory `.mjs` files via `?import` in dev,
 * so we serve raw `.mjs` files under `/vad/` and `/kokoro-ort/` directly before Vite transform.
 */
function serveOrtPublicMjsPlugin(): Plugin {
  return {
    name: 'serve-ort-public-mjs',
    configureServer(server) {
      server.middlewares.use((req, res, next) => {
        const rawUrl = req.url ?? '';
        const cleanPath = rawUrl.split('?')[0];
        if (
          (cleanPath.startsWith('/vad/') || cleanPath.startsWith('/kokoro-ort/')) &&
          cleanPath.endsWith('.mjs')
        ) {
          const publicDir = path.resolve(import.meta.dirname, 'public');
          const resolved = path.resolve(publicDir, `.${cleanPath}`);
          if (resolved.startsWith(publicDir) && fs.existsSync(resolved)) {
            res.statusCode = 200;
            res.setHeader('Content-Type', 'application/javascript; charset=utf-8');
            fs.createReadStream(resolved).pipe(res);
            return;
          }
        }
        next();
      });
    },
  };
}

export default defineConfig({
  plugins: [serveOrtPublicMjsPlugin(), react(), tailwindcss()],
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: backendHttpTarget,
        changeOrigin: true,
      },
      '/health': {
        target: backendHttpTarget,
        changeOrigin: true,
      },
      '/ws': {
        target: backendWsTarget,
        ws: true,
        changeOrigin: true,
      },
    },
  },
  worker: {
    format: 'es',
  },
  optimizeDeps: {
    exclude: ['onnxruntime-web', '@ricky0123/vad-web', 'kokoro-js', '@huggingface/transformers'],
  },
});
