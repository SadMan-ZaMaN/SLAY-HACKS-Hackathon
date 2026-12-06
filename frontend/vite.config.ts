import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    // During development the backend runs on port 8000. Sending /api requests
    // through Vite means the browser sees one address, so no CORS setup is needed.
    proxy: { "/api": "http://127.0.0.1:8000" },
  },
});
