import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// API routes in src/api/main.py. Forwarded to uvicorn so the app only ever
// talks to its own origin; that's what lets a phone on the same Wi-Fi use it.
// Keep in step with the api rewrites in vercel.json (a test checks this).
const API = 'http://127.0.0.1:8000';
export const apiPaths = ['/config', '/jobs', '/profile', '/automation', '/learned-answers', '/companies', '/discovery', '/extension', '/drafts', '/account', '/admin'];

// https://vitejs.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    strictPort: true,
    cors: true,
    proxy: Object.fromEntries(apiPaths.map((path) => [path, API])),
  },
});
