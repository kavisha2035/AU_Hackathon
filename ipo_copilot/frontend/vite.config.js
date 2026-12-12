import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
// /api -> FastAPI on :8000 (avoids CORS in dev)
export default defineConfig({
  plugins: [react()],
  server: { proxy: { "/api": { target: "http://localhost:8000", rewrite: (p) => p.replace(/^\/api/, "") } } },
});
