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

import { useState, useEffect, type ReactNode } from 'react';
import { liveDataSource } from '../data/api/client';

interface LoginGateProps {
  children: ReactNode;
}

export function LoginGate({ children }: LoginGateProps) {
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
        } else {
          // Token was rejected (expired/invalid). Clear and show login form.
          liveDataSource.clearSession();
          setAuthenticated(false);
        }
      })
      .finally(() => setVerifying(false));
  }, []);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError('');
    const ok = await liveDataSource.login(password.trim());
    setLoading(false);
    if (ok) {
      setAuthenticated(true);
      setPassword('');
    } else {
      setError('Invalid token. Check NETPULSE_DASHBOARD_TOKEN on the server.');
    }
  };

  if (verifying) {
    return (
      <div style={styles.page}>
        <p style={{ color: '#8b949e', fontSize: 13 }}>Verifying session…</p>
      </div>
    );
  }

  if (!authenticated) {
    return (
      <div style={styles.page}>
        <div style={styles.card}>
          <div style={styles.logoRow}>
            <div style={styles.logoIcon}>
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5">
                <path d="M5 12.55a11 11 0 0 1 14.08 0" />
                <path d="M1.42 9a16 16 0 0 1 21.16 0" />
                <path d="M8.53 16.11a6 6 0 0 1 6.95 0" />
                <circle cx="12" cy="20" r="1" fill="currentColor" />
              </svg>
            </div>
            <div>
              <div style={styles.logoTitle}>NetPulse</div>
              <div style={styles.logoSub}>Infrastructure observability</div>
            </div>
          </div>

          <h1 style={styles.heading}>Sign in to dashboard</h1>
          <p style={styles.hint}>
            Enter the value of <code style={styles.code}>NETPULSE_DASHBOARD_TOKEN</code> from
            your server configuration.
          </p>

          <form onSubmit={handleSubmit} style={{ marginTop: 20 }}>
            <label style={styles.label}>
              Dashboard token
              <input
                type="password"
                value={password}
                onChange={e => setPassword(e.target.value)}
                placeholder="Paste token here"
                autoFocus
                style={styles.input}
                disabled={loading}
              />
            </label>

            {error && (
              <p style={styles.errorText}>{error}</p>
            )}

            <button
              type="submit"
              disabled={loading || !password.trim()}
              style={{
                ...styles.button,
                opacity: loading || !password.trim() ? 0.5 : 1,
                cursor: loading || !password.trim() ? 'not-allowed' : 'pointer',
              }}
            >
              {loading ? 'Signing in…' : 'Sign in'}
            </button>
          </form>
        </div>
      </div>
    );
  }

  return <>{children}</>;
}

// ─── Inline styles (self-contained, no Tailwind) ─────────────────────────────

const styles = {
  page: {
    display: 'flex' as const,
    alignItems: 'center' as const,
    justifyContent: 'center' as const,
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
    display: 'flex' as const,
    alignItems: 'center' as const,
    gap: 12,
    marginBottom: 24,
  },
  logoIcon: {
    width: 40,
    height: 40,
    borderRadius: 8,
    background: 'rgba(31,111,235,0.15)',
    color: '#1f6feb',
    display: 'flex' as const,
    alignItems: 'center' as const,
    justifyContent: 'center' as const,
    flexShrink: 0 as const,
  },
  logoTitle: {
    fontSize: 15,
    fontWeight: 700 as const,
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
    fontWeight: 700 as const,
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
    display: 'block' as const,
    fontSize: 12,
    fontWeight: 600 as const,
    color: '#8b949e',
    marginBottom: 16,
    letterSpacing: '0.03em',
  },
  input: {
    display: 'block' as const,
    width: '100%',
    marginTop: 6,
    padding: '8px 12px',
    background: '#0d1117',
    border: '1px solid #30363d',
    borderRadius: 6,
    color: '#e6edf3',
    fontSize: 13,
    outline: 'none' as const,
    boxSizing: 'border-box' as const,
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
    fontWeight: 600 as const,
    marginTop: 4,
  },
} as const;
