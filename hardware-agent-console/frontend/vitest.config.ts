import { fileURLToPath, URL } from "node:url";
import { defineConfig } from "vitest/config";

export default defineConfig({
  resolve: {
    alias: {
      "@": fileURLToPath(new URL("./src", import.meta.url)),
    },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test/setup.ts"],
    css: false,
    // Windows + antivirus can lock Vitest's temp transform files across workers.
    pool: "forks",
    poolOptions: {
      forks: { singleFork: true },
    },
  },
});
