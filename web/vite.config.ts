import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// En développement, le serveur Vite relaie l'API (même origine, pas de CORS).
// En production, l'API sert elle-même le build sous /app (un seul service) ;
// chemins relatifs : le build fonctionne aussi derrière un préfixe (/api/app).
const api = process.env.EDUVANCE_API ?? "http://127.0.0.1:8000";
const proxied = ["/sessions", "/twin", "/notions", "/health"];

export default defineConfig({
  base: "./",
  plugins: [react()],
  server: {
    port: 5173,
    proxy: Object.fromEntries(proxied.map((path) => [path, api])),
  },
});
