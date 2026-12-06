import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    // FastAPI runs on :8010 in dev; in prod it serves this build itself (same origin).
    proxy: { "/api": "http://127.0.0.1:8010" },
  },
});
