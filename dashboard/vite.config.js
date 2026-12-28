import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const api = "http://localhost:8000";

// In development the page runs on its own port, so API calls are passed on to FastAPI.
export default defineConfig({
  plugins: [react()],
  server: { proxy: { "/stations": api, "/model": api, "/health": api } },
});
