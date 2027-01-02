import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// On a laptop the page and the service share one address, so the browser needs no extra permission.
const service = "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: { proxy: { "/api": { target: service, rewrite: (path) => path.replace(/^\/api/, "") } } },
});
