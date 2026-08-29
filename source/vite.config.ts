/**
 * @fileoverview Configures the project toolchain for vite.config.
 * Architectural boundary: Affects build-time or test-time tooling only and is not part of the shipped application workflow.
 */

import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { readFileSync } from 'node:fs'

const pkg = JSON.parse(readFileSync('./package.json', 'utf-8')) as { version: string }

export default defineConfig({
  define: {
    __APP_VERSION__: JSON.stringify(pkg.version),
  },
  plugins: [react(), tailwindcss()],
  server: {
    port: 5190,
    strictPort: false,
    watch: {
      ignored: ['**/data/**', '**/.venv/**', '**/.env', '**/dist/**'],
    },
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8766',
        changeOrigin: true,
      },
    },
  },
  preview: {
    port: 5190,
    strictPort: false,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8766',
        changeOrigin: true,
      },
    },
  },
})
