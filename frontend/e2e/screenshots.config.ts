import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: ".",
  testMatch: "screenshots.capture.ts",
  use: { baseURL: process.env.E2E_BASE_URL ?? "http://localhost:8010" },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
});
