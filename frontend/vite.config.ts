import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig(async ({ command, mode, isPreview }) => {
  const demo = command === 'serve' && !isPreview && mode === 'fixtures'
  return {
    cacheDir: demo ? 'node_modules/.vite-fixtures' : 'node_modules/.vite',
    plugins: [
      react(),
      tailwindcss(),
      demo && (await import('./dev/fixtures.ts')).fixtures(),
    ],
    server: { proxy: { '/api': 'http://127.0.0.1:8000' } },
  }
})
