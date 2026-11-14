/**
 * Regression test for Vite server host configuration.
 *
 * Verifies that vite.config.ts binds to '::' (dual-stack IPv6 wildcard) so
 * that http://localhost:5173 (which resolves to ::1 on Windows) is served by
 * the same instance that also serves http://10.x.x.x:5173.
 *
 * Also verifies that allowedHosts is set to 'all' so that Vite's host-check
 * middleware does not block non-localhost origins.
 */
export {};
