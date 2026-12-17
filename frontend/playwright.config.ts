import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: 'tests',
  workers: 1,
  outputDir: 'output/test-results',
  reporter: 'list',
  use: {
    baseURL: 'http://127.0.0.1:5184',
    ...(process.env.CI ? {} : { channel: 'chrome' }),
    screenshot: 'only-on-failure',
  },
  webServer: {
    command:
      'npm run dev -- --mode fixtures --host 127.0.0.1 --port 5184 --strictPort --bypass-lock',
    url: 'http://127.0.0.1:5184',
    reuseExistingServer: false,
  },
})
