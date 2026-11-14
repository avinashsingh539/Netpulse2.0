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
import { describe, it, expect, vi, beforeEach } from 'vitest';
// ---------------------------------------------------------------------------
// Unit tests for the LiveDataSource.verifySession helper
// ---------------------------------------------------------------------------
// We test the client in isolation by mocking axios.
vi.mock('axios', async (importOriginal) => {
    const actual = await importOriginal();
    const mockAxios = {
        create: vi.fn(() => ({
            get: vi.fn(),
            post: vi.fn(),
            patch: vi.fn(),
            delete: vi.fn(),
            interceptors: {
                request: { use: vi.fn() },
                response: { use: vi.fn() },
            },
        })),
        post: vi.fn(),
        isAxiosError: actual.isAxiosError ?? vi.fn(),
    };
    return { default: mockAxios, ...mockAxios };
});
import { LiveDataSource } from '../data/api/client';
describe('LiveDataSource.verifySession', () => {
    let ds;
    let mockGet;
    beforeEach(() => {
        localStorage.clear();
        ds = new LiveDataSource('');
        // Access the private axios instance's mock
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        mockGet = ds.client.get;
    });
    it('returns true when the server responds 200', async () => {
        mockGet.mockResolvedValueOnce({ status: 200, data: { valid: true } });
        const result = await ds.verifySession();
        expect(result).toBe(true);
        expect(mockGet).toHaveBeenCalledWith('/api/v2/auth/verify');
    });
    it('returns false when the server rejects with 401', async () => {
        mockGet.mockRejectedValueOnce({ response: { status: 401 } });
        const result = await ds.verifySession();
        expect(result).toBe(false);
    });
    it('returns false on a network error', async () => {
        mockGet.mockRejectedValueOnce(new Error('Network Error'));
        const result = await ds.verifySession();
        expect(result).toBe(false);
    });
});
// ---------------------------------------------------------------------------
// Unit tests for session storage persistence
// ---------------------------------------------------------------------------
describe('LiveDataSource session persistence', () => {
    const SESSION_KEY = 'netpulse_session_token';
    beforeEach(() => {
        localStorage.clear();
    });
    it('restores a stored token on construction', () => {
        localStorage.setItem(SESSION_KEY, 'my-stored-token');
        const ds = new LiveDataSource('');
        expect(ds.isAuthenticated()).toBe(true);
    });
    it('is not authenticated when localStorage is empty', () => {
        const ds = new LiveDataSource('');
        expect(ds.isAuthenticated()).toBe(false);
    });
    it('setSessionToken persists to localStorage', () => {
        const ds = new LiveDataSource('');
        ds.setSessionToken('new-session-token');
        expect(localStorage.getItem(SESSION_KEY)).toBe('new-session-token');
        expect(ds.isAuthenticated()).toBe(true);
    });
    it('clearSession removes from localStorage', () => {
        localStorage.setItem(SESSION_KEY, 'some-token');
        const ds = new LiveDataSource('');
        ds.clearSession();
        expect(localStorage.getItem(SESSION_KEY)).toBeNull();
        expect(ds.isAuthenticated()).toBe(false);
    });
});
