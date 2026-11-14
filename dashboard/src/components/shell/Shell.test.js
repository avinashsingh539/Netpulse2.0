import { jsx as _jsx } from "react/jsx-runtime";
/**
 * Regression tests for Shell.tsx and AppErrorBoundary.
 *
 * Covers:
 * 1. useActiveAlertCount renders without ReferenceError (ds was undefined).
 * 2. Alert summary returns zero — badge not shown.
 * 3. Alert summary returns non-zero count — badge shown.
 * 4. Alert summary API fails — no crash, badge shows last known count.
 * 5. Badge updates after subsequent poll.
 * 6. Shell does not register duplicate intervals on rerender.
 * 7. Shell failure is caught by AppErrorBoundary.
 * 8. Retry action remounts the app after AppErrorBoundary catches.
 */
import { render, screen, act, fireEvent } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
// ─── Mock liveDataSource and TopBar before importing Shell ───────────────────
vi.mock('../../data/api/client', () => ({
    liveDataSource: {
        alertSummary: vi.fn(),
    },
}));
// TopBar has its own setInterval(15s) for connection polling which
// causes vi.runAllTimersAsync to run forever. Mock it out for Shell tests.
vi.mock('./TopBar', () => ({
    TopBar: () => null,
}));
import { liveDataSource } from '../../data/api/client';
import { Shell } from './Shell';
import { AppErrorBoundary } from '../AppErrorBoundary';
// ─── Helpers ─────────────────────────────────────────────────────────────────
/** Render Shell inside the minimum required providers. */
function renderShell() {
    return render(_jsx(MemoryRouter, { initialEntries: ['/'], children: _jsx(Shell, {}) }));
}
function renderShellWithBoundary() {
    return render(_jsx(AppErrorBoundary, { children: _jsx(MemoryRouter, { initialEntries: ['/'], children: _jsx(Shell, {}) }) }));
}
// TopBar imports useThemeStore (Zustand) — no special mock needed.
// Shell renders <Outlet /> which is empty in MemoryRouter with no matching child routes.
// ─── Setup ───────────────────────────────────────────────────────────────────
beforeEach(() => {
    vi.useFakeTimers();
    vi.mocked(liveDataSource.alertSummary).mockResolvedValue({
        active: 0,
        acknowledged: 0,
        resolved: 0,
        critical: 0,
        warning: 0,
        info: 0,
        by_status: {},
        by_severity: {},
    });
});
afterEach(() => {
    vi.runOnlyPendingTimers();
    vi.useRealTimers();
    vi.clearAllMocks();
});
// ─── Tests ───────────────────────────────────────────────────────────────────
describe('Shell — useActiveAlertCount', () => {
    it('renders without ReferenceError (ds is not defined was the original crash)', async () => {
        // If the [ds] dep array bug is present, React throws during render.
        expect(() => renderShell()).not.toThrow();
        // Let the initial poll complete.
        await act(async () => {
            await vi.advanceTimersByTimeAsync(100);
        });
    });
    it('shows no badge when active alert count is zero', async () => {
        vi.mocked(liveDataSource.alertSummary).mockResolvedValue({
            active: 0, acknowledged: 0, resolved: 0,
            critical: 0, warning: 0, info: 0,
            by_status: {}, by_severity: {},
        });
        renderShell();
        await act(async () => { await vi.advanceTimersByTimeAsync(100); });
        // Badge spans only appear when count > 0
        const badges = document.querySelectorAll('.bg-red-500');
        expect(badges).toHaveLength(0);
    });
    it('shows badge with correct count when active alerts > 0', async () => {
        vi.mocked(liveDataSource.alertSummary).mockResolvedValue({
            active: 3, acknowledged: 0, resolved: 0,
            critical: 2, warning: 1, info: 0,
            by_status: {}, by_severity: {},
        });
        renderShell();
        await act(async () => { await vi.advanceTimersByTimeAsync(100); });
        // Both the icon-overlay badge and the row badge render the count.
        const badges = document.querySelectorAll('.bg-red-500');
        expect(badges.length).toBeGreaterThan(0);
        expect(badges[0].textContent).toBe('3');
    });
    it('caps badge at 99+ when count > 99', async () => {
        vi.mocked(liveDataSource.alertSummary).mockResolvedValue({
            active: 150, acknowledged: 0, resolved: 0,
            critical: 150, warning: 0, info: 0,
            by_status: {}, by_severity: {},
        });
        renderShell();
        await act(async () => { await vi.advanceTimersByTimeAsync(100); });
        const badges = document.querySelectorAll('.bg-red-500');
        expect(badges.length).toBeGreaterThan(0);
        expect(badges[0].textContent).toBe('99+');
    });
    it('does not crash when alertSummary API throws', async () => {
        vi.mocked(liveDataSource.alertSummary).mockRejectedValue(new Error('Network error'));
        // Should not throw — error is caught inside the hook.
        expect(() => renderShell()).not.toThrow();
        await act(async () => { await vi.advanceTimersByTimeAsync(100); });
        // Badge is absent (count stays 0 on error).
        const badges = document.querySelectorAll('.bg-red-500');
        expect(badges).toHaveLength(0);
    });
    it('updates badge after a subsequent 30 s poll', async () => {
        // First poll returns 0.
        vi.mocked(liveDataSource.alertSummary).mockResolvedValueOnce({
            active: 0, acknowledged: 0, resolved: 0,
            critical: 0, warning: 0, info: 0,
            by_status: {}, by_severity: {},
        });
        // Second poll (after 30 s) returns 2.
        vi.mocked(liveDataSource.alertSummary).mockResolvedValueOnce({
            active: 2, acknowledged: 0, resolved: 0,
            critical: 1, warning: 1, info: 0,
            by_status: {}, by_severity: {},
        });
        renderShell();
        // Initial poll.
        await act(async () => { await vi.advanceTimersByTimeAsync(100); });
        expect(document.querySelectorAll('.bg-red-500')).toHaveLength(0);
        // Advance 30 s to trigger next interval.
        await act(async () => {
            vi.advanceTimersByTime(30_000);
            await vi.advanceTimersByTimeAsync(100);
        });
        const badges = document.querySelectorAll('.bg-red-500');
        expect(badges.length).toBeGreaterThan(0);
        expect(badges[0].textContent).toBe('2');
    });
    it('registers exactly one interval and clears it on unmount', async () => {
        const setIntervalSpy = vi.spyOn(globalThis, 'setInterval');
        const clearIntervalSpy = vi.spyOn(globalThis, 'clearInterval');
        const { unmount, rerender } = renderShell();
        await act(async () => { await vi.advanceTimersByTimeAsync(100); });
        // Only one interval should be registered.
        const alertPollingCalls = setIntervalSpy.mock.calls.filter(args => args[1] === 30_000);
        expect(alertPollingCalls).toHaveLength(1);
        // Rerender must not register a second interval.
        rerender(_jsx(MemoryRouter, { initialEntries: ['/'], children: _jsx(Shell, {}) }));
        const alertPollingCallsAfterRerender = setIntervalSpy.mock.calls.filter(args => args[1] === 30_000);
        expect(alertPollingCallsAfterRerender).toHaveLength(1);
        // Unmount must clear the interval.
        unmount();
        expect(clearIntervalSpy).toHaveBeenCalled();
    });
});
describe('AppErrorBoundary', () => {
    // Suppress React's own console.error for expected error boundary tests.
    let consoleErrorSpy;
    beforeEach(() => {
        consoleErrorSpy = vi.spyOn(console, 'error').mockImplementation(() => { });
    });
    afterEach(() => {
        consoleErrorSpy.mockRestore();
    });
    function AlwaysCrashes() {
        throw new Error('Deliberate Shell explosion');
    }
    it('catches a Shell-level throw and shows the fallback', () => {
        render(_jsx(AppErrorBoundary, { children: _jsx(AlwaysCrashes, {}) }));
        expect(screen.getByTestId('app-error-boundary-fallback')).toBeInTheDocument();
        expect(screen.getByText(/Deliberate Shell explosion/)).toBeInTheDocument();
        expect(screen.getByTestId('app-error-retry')).toBeInTheDocument();
        expect(screen.getByTestId('app-error-reload')).toBeInTheDocument();
    });
    it('shows Retry and Reload buttons in the fallback', () => {
        render(_jsx(AppErrorBoundary, { children: _jsx(AlwaysCrashes, {}) }));
        expect(screen.getByRole('button', { name: 'Retry' })).toBeInTheDocument();
        expect(screen.getByRole('button', { name: 'Reload page' })).toBeInTheDocument();
    });
    it('remounts children after Retry is clicked', () => {
        let shouldCrash = true;
        function MaybeCrashes() {
            if (shouldCrash)
                throw new Error('Explosion');
            return _jsx("div", { "data-testid": "recovered", children: "Recovered" });
        }
        render(_jsx(AppErrorBoundary, { children: _jsx(MaybeCrashes, {}) }));
        expect(screen.getByTestId('app-error-boundary-fallback')).toBeInTheDocument();
        // Fix the crash before retrying.
        shouldCrash = false;
        fireEvent.click(screen.getByTestId('app-error-retry'));
        expect(screen.getByTestId('recovered')).toBeInTheDocument();
        expect(screen.queryByTestId('app-error-boundary-fallback')).not.toBeInTheDocument();
    });
    it('logs the error and component stack to console.error', () => {
        render(_jsx(AppErrorBoundary, { children: _jsx(AlwaysCrashes, {}) }));
        expect(consoleErrorSpy).toHaveBeenCalledWith('[AppErrorBoundary] Application error:', expect.any(Error));
    });
    it('wraps Shell without crashing when Shell renders normally', async () => {
        expect(() => renderShellWithBoundary()).not.toThrow();
        await act(async () => { await vi.advanceTimersByTimeAsync(100); });
        // Fallback must NOT be visible when there is no error.
        expect(screen.queryByTestId('app-error-boundary-fallback')).not.toBeInTheDocument();
    });
});
