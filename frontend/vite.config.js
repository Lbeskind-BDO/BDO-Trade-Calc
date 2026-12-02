import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import { readFileSync } from 'node:fs'

const VERSION = JSON.parse(readFileSync(new URL('./package.json', import.meta.url))).version
const BUILD_ID = String(Date.now())
// 새 버전 감지용 version.json (웹앱이 주기적으로 확인)
const versionFile = () => ({ name: 'version-json', apply: 'build', generateBundle() { this.emitFile({ type: 'asset', fileName: 'version.json', source: JSON.stringify({ v: VERSION, b: BUILD_ID }) }) } })

// 웹앱(--mode cloud)일 때만 PWA 태그를 index.html에 주입
const pwa = (cloud) => ({
  name: 'pwa-head',
  transformIndexHtml: (html) => (!cloud ? html : html.replace('</head>',
    `    <link rel="manifest" href="/pwa/manifest.webmanifest" crossorigin="use-credentials" />
    <link rel="apple-touch-icon" href="/pwa/apple-touch-icon.png" />
    <meta name="theme-color" content="#1e1c1a" />
    <meta name="robots" content="noindex,nofollow,noarchive,nosnippet,noai,noimageai" />
    <meta name="apple-mobile-web-app-capable" content="yes" />
  </head>`)),
})

export default defineConfig(({ mode }) => ({
  plugins: [react(), pwa(mode === 'cloud'), versionFile()],
  define: { __APP_VERSION__: JSON.stringify(VERSION), __BUILD_ID__: JSON.stringify(BUILD_ID) },
  build: { rollupOptions: { output: { entryFileNames: 'assets/app.js', chunkFileNames: 'assets/[name].js', assetFileNames: 'assets/app[extname]' } } },
  server: { port: 5173, proxy: { '/api': 'http://127.0.0.1:8765' }, fs: { allow: ['..'] } },
}))
