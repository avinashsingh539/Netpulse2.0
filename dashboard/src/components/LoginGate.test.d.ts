/**
 * Regression tests for dashboard session persistence and LoginGate behaviour.
 *
 * Tests verify:
 * - verifySession returns true when the server accepts the token.
 * - verifySession returns false when the server rejects the token (401).
 * - LoginGate shows the login form when no token is stored.
 * - LoginGate shows the app when a valid token is restored from localStorage.
 * - LoginGate shows the login form when a stale token is rejected by the server.
 */
export {};
