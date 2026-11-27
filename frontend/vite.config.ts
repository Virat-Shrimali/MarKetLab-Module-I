import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The API runs on :8000 in development; proxying keeps the client free of CORS and absolute URLs.
export default defineConfig({
  plugins: [react()],
  server: { proxy: { "/games": { target: "http://localhost:8000", ws: true } } },
});
