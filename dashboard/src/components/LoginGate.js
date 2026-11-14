import { Fragment as _Fragment, jsx as _jsx, jsxs as _jsxs } from "react/jsx-runtime";
/**
 * LoginGate — wraps the application and shows a password prompt when the
 * dashboard session is not authenticated.
 *
 * Authentication model:
 * - The backend issues short-lived session tokens via POST /api/v2/auth/login.
 * - The session token is stored in localStorage and restored on page refresh.
 * - If the token is missing or the server rejects it (401), this gate shows the
 *   login form.
 * - The raw NETPULSE_DASHBOARD_TOKEN secret is NEVER exposed in frontend source
 *   or environment variables. The user enters it once; it is exchanged for a
 *   server-issued session token and then discarded.
 */
import { useState, useEffect } from 'react';
import { liveDataSource } from '../data/api/client';
export function LoginGate({ children }) {
    const [authenticated, setAuthenticated] = useState(liveDataSource.isAuthenticated());
    const [password, setPassword] = useState('');
    const [error, setError] = useState('');
    const [loading, setLoading] = useState(false);
    // On first mount, verify the restored session is still valid.
    const [verifying, setVerifying] = useState(liveDataSource.isAuthenticated());
    useEffect(() => {
        if (!liveDataSource.isAuthenticated()) {
            setVerifying(false);
            return;
        }
        // Probe the authenticated verify endpoint to confirm the restored token
        // is still accepted by the current server process (e.g. after a restart
        // that invalidated in-memory sessions).
        liveDataSource.verifySession()
            .then((valid) => {
            if (valid) {
                setAuthenticated(true);
            }
            else {
                // Token was rejected (expired/invalid). Clear and show login form.
                liveDataSource.clearSession();
                setAuthenticated(false);
            }
        })
            .finally(() => setVerifying(false));
    }, []);
    const handleSubmit = async (e) => {
        e.preventDefault();
        setLoading(true);
        setError('');
        const ok = await liveDataSource.login(password.trim());
        setLoading(false);
        if (ok) {
            setAuthenticated(true);
            setPassword('');
        }
        else {
            setError('Invalid token. Check NETPULSE_DASHBOARD_TOKEN on the server.');
        }
    };
    if (verifying) {
        return (_jsx("div", { style: styles.page, children: _jsx("p", { style: { color: '#8b949e', fontSize: 13 }, children: "Verifying session\u2026" }) }));
    }
    if (!authenticated) {
        return (_jsx("div", { style: styles.page, children: _jsxs("div", { style: styles.card, children: [_jsxs("div", { style: styles.logoRow, children: [_jsx("div", { style: styles.logoIcon, children: _jsxs("svg", { width: "20", height: "20", viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", strokeWidth: "2.5", children: [_jsx("path", { d: "M5 12.55a11 11 0 0 1 14.08 0" }), _jsx("path", { d: "M1.42 9a16 16 0 0 1 21.16 0" }), _jsx("path", { d: "M8.53 16.11a6 6 0 0 1 6.95 0" }), _jsx("circle", { cx: "12", cy: "20", r: "1", fill: "currentColor" })] }) }), _jsxs("div", { children: [_jsx("div", { style: styles.logoTitle, children: "NetPulse" }), _jsx("div", { style: styles.logoSub, children: "Infrastructure observability" })] })] }), _jsx("h1", { style: styles.heading, children: "Sign in to dashboard" }), _jsxs("p", { style: styles.hint, children: ["Enter the value of ", _jsx("code", { style: styles.code, children: "NETPULSE_DASHBOARD_TOKEN" }), " from your server configuration."] }), _jsxs("form", { onSubmit: handleSubmit, style: { marginTop: 20 }, children: [_jsxs("label", { style: styles.label, children: ["Dashboard token", _jsx("input", { type: "password", value: password, onChange: e => setPassword(e.target.value), placeholder: "Paste token here", autoFocus: true, style: styles.input, disabled: loading })] }), error && (_jsx("p", { style: styles.errorText, children: error })), _jsx("button", { type: "submit", disabled: loading || !password.trim(), style: {
                                    ...styles.button,
                                    opacity: loading || !password.trim() ? 0.5 : 1,
                                    cursor: loading || !password.trim() ? 'not-allowed' : 'pointer',
                                }, children: loading ? 'Signing in…' : 'Sign in' })] })] }) }));
    }
    return _jsx(_Fragment, { children: children });
}
// ─── Inline styles (self-contained, no Tailwind) ─────────────────────────────
const styles = {
    page: {
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        minHeight: '100vh',
        background: '#0d1117',
        fontFamily: '-apple-system, "Segoe UI", system-ui, sans-serif',
        padding: '24px',
    },
    card: {
        background: '#161b22',
        border: '1px solid #30363d',
        borderRadius: 10,
        padding: '32px 28px',
        width: '100%',
        maxWidth: 400,
    },
    logoRow: {
        display: 'flex',
        alignItems: 'center',
        gap: 12,
        marginBottom: 24,
    },
    logoIcon: {
        width: 40,
        height: 40,
        borderRadius: 8,
        background: 'rgba(31,111,235,0.15)',
        color: '#1f6feb',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        flexShrink: 0,
    },
    logoTitle: {
        fontSize: 15,
        fontWeight: 700,
        color: '#e6edf3',
        lineHeight: 1.2,
    },
    logoSub: {
        fontSize: 11,
        color: '#8b949e',
        marginTop: 2,
    },
    heading: {
        fontSize: 18,
        fontWeight: 700,
        color: '#e6edf3',
        marginBottom: 8,
    },
    hint: {
        fontSize: 12,
        color: '#8b949e',
        lineHeight: 1.6,
    },
    code: {
        fontFamily: 'Consolas, "Courier New", monospace',
        fontSize: 11,
        background: '#21262d',
        padding: '1px 5px',
        borderRadius: 3,
        color: '#a5d6ff',
    },
    label: {
        display: 'block',
        fontSize: 12,
        fontWeight: 600,
        color: '#8b949e',
        marginBottom: 16,
        letterSpacing: '0.03em',
    },
    input: {
        display: 'block',
        width: '100%',
        marginTop: 6,
        padding: '8px 12px',
        background: '#0d1117',
        border: '1px solid #30363d',
        borderRadius: 6,
        color: '#e6edf3',
        fontSize: 13,
        outline: 'none',
        boxSizing: 'border-box',
    },
    errorText: {
        fontSize: 12,
        color: '#f85149',
        marginBottom: 12,
        marginTop: -8,
    },
    button: {
        width: '100%',
        padding: '10px',
        background: '#1f6feb',
        color: '#fff',
        border: 'none',
        borderRadius: 6,
        fontSize: 13,
        fontWeight: 600,
        marginTop: 4,
    },
};
