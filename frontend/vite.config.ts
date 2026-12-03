import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The UI calls /api/... and the proxy strips the prefix, so /api/v1/runs reaches the backend as /v1/runs.
const target = process.env.P50_API_URL || "http://127.0.0.1:8250";
const proxy = {
  "/api": { target, changeOrigin: false, rewrite: (path: string) => path.replace(/^\/api/, "") },
  // Swagger UI, served by the API at /docs, requests the spec from the absolute path /openapi.json.
  "/openapi.json": { target, changeOrigin: false },
};

export default defineConfig({
  plugins: [react()],
  server: { host: "127.0.0.1", port: 5250, strictPort: true, proxy },
  preview: { host: "127.0.0.1", port: 5250, strictPort: true, proxy },
});
