import { defineConfig } from "../../frontend/node_modules/@playwright/test";

export default defineConfig({
  testDir: ".",
  workers: 1,
  timeout: 60000,
  reporter: "list",
  use: {
    baseURL: "http://127.0.0.1:8010",
    ...(process.env.CI ? {} : { channel: "chrome" }),
    screenshot: "only-on-failure",
  },
  webServer: {
    command: process.env.CI
      ? "python3 run_live_server.py"
      : "..\\..\\.venv\\Scripts\\python.exe run_live_server.py",
    cwd: ".",
    url: "http://127.0.0.1:8010/api/health",
    reuseExistingServer: false,
    timeout: 30000,
  },
});
