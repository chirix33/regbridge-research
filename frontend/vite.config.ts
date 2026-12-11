import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// The dev server forwards API calls to the RegBridge backend. Set RG_API_URL when port 8000 is taken.
const apiUrl = process.env.RG_API_URL ?? "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    proxy: {
      "/api": apiUrl,
      "/health": apiUrl,
    },
  },
  test: {
    environment: "jsdom",
    setupFiles: "./src/test/setup.ts",
    css: true,
    include: ["src/test/**/*.{test,spec}.{ts,tsx}", "src/features/**/*.test.{ts,tsx}"],
  },
});
