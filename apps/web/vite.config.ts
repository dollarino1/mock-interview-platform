import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    // FastAPI runs on :8010 in dev; in prod it serves this build itself (same origin).
    proxy: { "/api": "http://127.0.0.1:8010" },
  },
  build: {
    // The lazily loaded call screen is ~830 kB (~235 kB gzipped): livekit-client (WebRTC, ~630 kB)
    // plus React Flow (~180 kB). The entry chunk stays ~225 kB. Manual vendor chunk groups were
    // tried and broke React Flow's module init order at runtime, so the call screen stays one chunk.
    chunkSizeWarningLimit: 900,
  },
});
