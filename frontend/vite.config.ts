import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "");
  return {
    plugins: [react(), tailwindcss()],
    server: {
      // Bind to a specific address only, never all interfaces (0.0.0.0).
      host: process.env.VITE_DEV_HOST ?? env.VITE_DEV_HOST ?? "127.0.0.1",
      port: 5173,
      strictPort: true,
    },
  };
});
