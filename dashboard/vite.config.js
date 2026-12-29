import { fileURLToPath } from "node:url";

import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const api = "http://localhost:8000";
const file = (path) => fileURLToPath(new URL(path, import.meta.url));

// Two versions of one map. The normal build asks the API. `--mode pages` needs no server: it is put on
// GitHub Pages, under /bixi_predictor/, and takes its model files from public/.
export default defineConfig(({ mode }) => {
  const pages = mode === "pages";
  return {
    plugins: [react()],
    base: pages ? "/bixi_predictor/" : "/",
    publicDir: pages && "public",
    build: { outDir: pages ? "dist-pages" : "dist" },
    resolve: { alias: { "#source": file(pages ? "./src/browser/source.js" : "./src/server.js") } },
    // In development the page runs on its own port, so API calls are passed on to FastAPI.
    server: { proxy: pages ? {} : { "/stations": api, "/model": api, "/health": api } },
  };
});
