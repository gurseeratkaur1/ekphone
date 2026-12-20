import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// Match the public site's /v1 routing and the localhost Cognito callback during development.
export default defineConfig(({ mode }) => {
  const target = loadEnv(mode, ".", "").VITE_API_BASE;
  const local = { port: 3000, strictPort: true, proxy: { "/v1": { target, changeOrigin: true } } };
  return {
    plugins: [react(), tailwindcss()],
    server: local,
    preview: local,
  };
});
