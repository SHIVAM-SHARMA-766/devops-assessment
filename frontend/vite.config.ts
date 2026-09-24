import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    // Same-origin in dev too, so cookie behaviour matches production exactly.
    proxy: {
      "/api": { target: "http://127.0.0.1:8001", changeOrigin: true, ws: true },
    },
  },
});
