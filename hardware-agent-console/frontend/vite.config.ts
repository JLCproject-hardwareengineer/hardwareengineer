import { fileURLToPath, URL } from "node:url";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      "@": fileURLToPath(new URL("./src", import.meta.url)),
    },
  },
  // @novnc/novnc 1.7 uses top-level await for WebCodecs capability probing.
  build: {
    target: "esnext",
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (!id.includes("node_modules")) return undefined;
          if (id.includes("@xyflow") || id.includes("@tanstack")) return "flow-data";
          if (id.includes("@radix-ui")) return "radix";
          if (id.includes("@microsoft/fetch-event-source")) return "sse";
          if (
            id.includes("/react/") ||
            id.includes("/react-dom/") ||
            id.includes("/react-router") ||
            id.includes("/scheduler/") ||
            id.includes("/zustand/")
          ) {
            return "react-core";
          }
          return undefined;
        },
      },
    },
  },
  optimizeDeps: {
    esbuildOptions: {
      target: "esnext",
    },
  },
  server: {
    port: 5173,
    proxy: {
      // Hardware Agent Studio backend (backend/studio_server.py)
      "/api/studio": {
        target: "http://127.0.0.1:8010",
        changeOrigin: true,
      },
      "/api": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
    },
  },
});
