// Serves the on-call phone app's web build (phone/build/web) next to the demo API, so it calls /api on
// its own origin (the API has no CORS). Build it first: cd phone && flutter build web --no-web-resources-cdn
// Then: cd web && npx vite preview --config phone-preview.config.mjs   (http://127.0.0.1:4175)
import { fileURLToPath } from "node:url";

const phone = fileURLToPath(new URL("../phone/build/web", import.meta.url));

export default {
  root: phone,
  build: { outDir: phone },
  preview: { host: "127.0.0.1", port: 4175, strictPort: true, proxy: { "/api": "http://127.0.0.1:8001" } },
};
