/**
 * Regression test for Vite server host configuration.
 *
 * Verifies that vite.config.ts:
 *  - Binds to '::' (dual-stack IPv6 wildcard) so that http://localhost:5173
 *    (which resolves to ::1 on Windows) is served by the same instance that
 *    also serves http://10.x.x.x:5173.
 *  - Does NOT set allowedHosts: true or allowedHosts: 'all', which would
 *    disable hostname validation and expose the dev server to DNS-rebinding.
 *  - Proxies /api to 127.0.0.1:8000 (not localhost:8000) to avoid IPv6/IPv4
 *    ambiguity on the proxy path.
 */
import { describe, it, expect } from 'vitest';
import { readFileSync } from 'fs';
import { resolve } from 'path';
// __dirname = dashboard/src/app → ../../ = dashboard/
const CONFIG_PATH = resolve(__dirname, '../../vite.config.ts');
describe('vite.config.ts — host binding', () => {
    let configSource;
    try {
        configSource = readFileSync(CONFIG_PATH, 'utf-8');
    }
    catch {
        configSource = '';
    }
    it('binds to "::" (dual-stack IPv6 wildcard) not "0.0.0.0"', () => {
        expect(configSource).toContain("host: '::'");
        expect(configSource).not.toMatch(/host:\s*'0\.0\.0\.0'/);
    });
    it('does not set allowedHosts: true (DNS-rebinding risk)', () => {
        // allowedHosts: true disables all hostname validation — must not be present.
        expect(configSource).not.toMatch(/allowedHosts:\s*true/);
    });
    it('does not set allowedHosts: "all" (DNS-rebinding risk)', () => {
        // allowedHosts: 'all' is the Vite v2 equivalent of true — also insecure.
        expect(configSource).not.toMatch(/allowedHosts:\s*['"]all['"]/);
    });
    it('proxies /api to 127.0.0.1:8000 (not localhost:8000)', () => {
        // Using 127.0.0.1 avoids the same IPv6/IPv4 ambiguity on the proxy path.
        expect(configSource).toContain("'http://127.0.0.1:8000'");
        expect(configSource).not.toContain("'http://localhost:8000'");
    });
});
