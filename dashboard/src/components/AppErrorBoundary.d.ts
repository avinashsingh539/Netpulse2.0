/**
 * Application-level React ErrorBoundary.
 *
 * Sits above <Shell> in the component tree. If Shell or any other top-level
 * component throws during render, this boundary catches the error and shows a
 * recoverable fallback instead of a completely white browser page.
 *
 * Keep this separate from ChartErrorBoundary — chart failures are isolated
 * inside DeviceDetail; this boundary is a last-resort safety net for the whole
 * app shell.
 */
import { Component, type ErrorInfo, type ReactNode } from 'react';
interface Props {
    children: ReactNode;
}
interface State {
    hasError: boolean;
    error: Error | null;
    errorInfo: ErrorInfo | null;
    /** Incremented on retry to force a full remount of the child tree. */
    generation: number;
}
export declare class AppErrorBoundary extends Component<Props, State> {
    constructor(props: Props);
    static getDerivedStateFromError(error: Error): Partial<State>;
    componentDidCatch(error: Error, info: ErrorInfo): void;
    private handleRetry;
    private handleReload;
    render(): import("react").JSX.Element;
}
export {};
