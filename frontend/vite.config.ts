import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// API target: the LB (8080) once Traefik runs; a single API (8001) during early dev.
const target = process.env.VITE_API_TARGET ?? "http://127.0.0.1:8001";
const apiPaths = "^/(healthz|readyz|slo|services|datasets|preview|export|runs|incidents|control|platform|evidence|history|calibration|postmortems|agent|integrations|chat|tasks|scenarios)";

export default defineConfig({
  plugins: [react()],
  server: { port: 5173, proxy: { [apiPaths]: { target, changeOrigin: true } } },
});
