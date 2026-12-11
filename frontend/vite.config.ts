import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// `npm run dev` serves the UI on :5180 and forwards API calls to the backend.
const backend = process.env.MISSION95_BACKEND ?? "http://127.0.0.1:3010";

export default defineConfig({
  plugins: [react()],
  server: { port: 5180, proxy: { "/v1": backend, "/api": backend } },
});
