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
import { type ReactNode } from 'react';
interface LoginGateProps {
    children: ReactNode;
}
export declare function LoginGate({ children }: LoginGateProps): import("react").JSX.Element;
export {};
