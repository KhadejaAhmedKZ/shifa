import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { cspString } from "./csp.js";

// In dev: base "/" and a proxy to the local FastAPI backend on :8000
// (override with SANADI_API=http://localhost:8010 if that port is taken).
// In build:
//   - Vercel (VERCEL=1): the site lives at the root of its own address, and
//     vercel.json forwards /api/* to the Render backend.
//   - GitHub Pages (project site): base must match the repo name.
const onVercel = !!process.env.VERCEL;
const PAGES_URL = "https://khadejaahmedkz.github.io/shifa/";
const siteUrl = onVercel && process.env.VERCEL_PROJECT_PRODUCTION_URL
  ? `https://${process.env.VERCEL_PROJECT_PRODUCTION_URL}/`
  : PAGES_URL;

export default defineConfig(({ command }) => ({
  plugins: [
    react(),
    // Share previews (og:url / og:image) point at whichever site was built.
    { name: "site-url", transformIndexHtml: (html) => html.replaceAll(PAGES_URL, siteUrl) },
    // Item 27: GitHub Pages cannot send headers, so its build carries the policy
    // as a <meta> tag. Vercel sends it as a real header (vercel.json). Not used
    // by the dev server, whose hot reload needs inline scripts.
    {
      name: "csp-meta",
      apply: "build",
      transformIndexHtml: (html) => {
        let api = "";
        try { api = process.env.VITE_API_URL ? new URL(process.env.VITE_API_URL).origin : ""; } catch { /* relative */ }
        const tag = `<meta http-equiv="Content-Security-Policy" content="${cspString(api, { meta: true })}" />`;
        return html.replace("<meta charset=\"UTF-8\" />", `<meta charset="UTF-8" />\n    ${tag}`);
      },
    },
  ],
  base: command === "build" && !onVercel ? "/shifa/" : "/",
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: process.env.SANADI_API || "http://localhost:8000",
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api/, ""),
      },
    },
  },
}));
