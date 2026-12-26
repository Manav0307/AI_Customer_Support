import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const api = "http://127.0.0.1:8010";

export default defineConfig({
  plugins: [react()],
  // Our page policy allows files from this site only, so nothing may be embedded as data.
  build: { assetsInlineLimit: 0 },
  server: { proxy: { "/api": api, "/health": api } },
});
