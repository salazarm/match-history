import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  base: "/renderer/",
  build: { manifest: true, outDir: "../renderer", emptyOutDir: true, sourcemap: true },
  server: {
    proxy: {
      "/api": "http://127.0.0.1:8766",
      "/cache": "http://127.0.0.1:8766",
      "/assets": "http://127.0.0.1:8766",
    },
  },
  test: { environment: "jsdom", globals: true, setupFiles: ["./src/test-setup.ts"] },
});
