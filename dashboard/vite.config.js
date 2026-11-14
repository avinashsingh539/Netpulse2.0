import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';
import { defineConfig } from 'vite';
export default defineConfig({
    plugins: [react(), tailwindcss()],
    resolve: {
        // Prefer TypeScript sources over any pre-compiled .js artifacts.
        // Default Vite order places .js before .tsx/.ts which allows stale compiled
        // JavaScript files to shadow updated TypeScript sources.
        extensions: ['.mjs', '.tsx', '.ts', '.jsx', '.js', '.json'],
    },
    server: {
        // Bind to '::' (IPv6 wildcard). On dual-stack Windows systems, binding '::'
        // creates a single socket that accepts connections on BOTH IPv4 (0.0.0.0)
        // and IPv6 (::1). This fixes the common Windows issue where 'localhost'
        // resolves to ::1 (IPv6) first but Vite only listens on IPv4 (0.0.0.0),
        // causing http://localhost:5173 to return 404 while the LAN IP works.
        host: '::',
        port: 5173,
        strictPort: true,
        // allowedHosts is intentionally omitted (Vite default).
        // Vite's default host validation allows localhost, 127.0.0.1, and LAN
        // IP addresses, which covers all supported access paths.  Using a wildcard
        // value would disable hostname validation entirely and expose the dev
        // server to DNS-rebinding attacks.
        proxy: {
            '/api': {
                // All browser API calls go through Vite's server-side proxy to FastAPI.
                // This means the browser uses same-origin relative paths (/api/v2/...)
                // and the proxy forwards to 127.0.0.1:8000 regardless of which network
                // address the user opened the dashboard from.
                target: 'http://127.0.0.1:8000',
                changeOrigin: true,
                secure: false,
            },
        },
    },
    preview: { host: '::', port: 4173 },
});
