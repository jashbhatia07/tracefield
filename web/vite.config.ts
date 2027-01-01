import { defineConfig } from "vite";
export default defineConfig({
  base: "./",
  publicDir: process.env.WORKBENCH_DEMO_DATA || "public",
  server: { proxy: { "/api": "http://127.0.0.1:8042" } },
});
