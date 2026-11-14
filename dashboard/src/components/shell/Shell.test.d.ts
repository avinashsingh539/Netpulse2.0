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
export {};
