/**
 * @fileoverview Configures the project toolchain for vite.config.
 * Architectural boundary: Affects build-time or test-time tooling only and is not part of the shipped application workflow.
 */

import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { VitePWA } from 'vite-plugin-pwa'
import { readFileSync } from 'node:fs'

const pkg = JSON.parse(readFileSync('./package.json', 'utf-8')) as { version: string }

export default defineConfig({
  define: {
    __APP_VERSION__: JSON.stringify(pkg.version),
  },
  plugins: [
    react(),
    tailwindcss(),
    VitePWA({
      // PWA shells must not keep an old API client after a backend update.
      registerType: 'autoUpdate',
      injectRegister: 'auto',
      includeAssets: [],
      manifest: {
        name: '沈昼 Morning Brief',
        short_name: '晨报',
        description: '有出处的中文晨报网站',
        theme_color: '#1a1520',
        background_color: '#0f0d12',
        display: 'standalone',
        orientation: 'portrait-primary',
        scope: '/',
        start_url: '/',
        categories: ['productivity', 'utilities'],
        lang: 'zh-CN',
        icons: [],
      },
      workbox: {
        globPatterns: ['**/*.{js,css,html,ico,svg,png,woff2,json}'],
        navigateFallback: '/index.html',
        // OAuth callbacks are real backend navigations. Never replace them with
        // the cached SPA shell, or the provider code is consumed without the UI
        // ever seeing the authoritative callback result.
        navigateFallbackDenylist: [/^\/api\//],
        skipWaiting: true,
        clientsClaim: true,
        cleanupOutdatedCaches: true,
        runtimeCaching: [
          {
            urlPattern: /^https:\/\/fonts\.(?:googleapis|gstatic)\.com\/.*/i,
            handler: 'CacheFirst',
            options: {
              cacheName: 'google-fonts',
              expiration: { maxEntries: 12, maxAgeSeconds: 60 * 60 * 24 * 365 },
            },
          },
          {
            urlPattern: /\/api\/.*/i,
            handler: 'NetworkOnly',
          },
        ],
      },
      devOptions: {
        enabled: false,
      },
    }),
  ],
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
