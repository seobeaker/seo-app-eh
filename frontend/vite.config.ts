/// <reference types="vitest/config" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// In dev, the Vite server proxies /api to the FastAPI backend.
const target = process.env.VITE_API_TARGET ?? "http://localhost:8005";

export default defineConfig({
  plugins: [react()],
  server: { port: 5178, proxy: { "/api": { target, changeOrigin: true } } },
  test: { environment: "node" },
});
