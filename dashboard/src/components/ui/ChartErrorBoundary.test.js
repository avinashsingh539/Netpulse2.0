import { jsx as _jsx, jsxs as _jsxs } from "react/jsx-runtime";
/**
 * ChartErrorBoundary unit tests.
 *
 * Verifies that an exception thrown inside a chart component:
 * - Is caught by the boundary (page does not go white).
 * - Shows a visible error card with the chart name.
 * - Provides a Retry button that remounts the chart.
 * - Logs a structured diagnostic to the console.
 * - Does not propagate to the parent component tree.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import React from 'react';
import { ChartErrorBoundary } from './ChartErrorBoundary';
// A component that always throws synchronously during render.
function AlwaysCrashes() {
    throw new Error('Deliberate test explosion');
}
// A component that renders normally.
function RendersOk() {
    return _jsx("div", { "data-testid": "healthy-chart", children: "Chart rendered" });
}
// Suppress the expected React error boundary console.error noise from jsdom.
const originalConsoleError = console.error;
beforeEach(() => {
    console.error = (...args) => {
        // Allow our own structured log through; suppress React's internal
        // "The above error occurred in the..." boundary noise.
        const msg = typeof args[0] === 'string' ? args[0] : '';
        if (msg.includes('The above error occurred') || msg.includes('Error boundaries'))
            return;
        originalConsoleError(...args);
    };
});
describe('ChartErrorBoundary', () => {
    it('shows the error fallback when a child throws', () => {
        render(_jsx(ChartErrorBoundary, { chartName: "Test Chart", children: _jsx(AlwaysCrashes, {}) }));
        expect(screen.getByRole('alert')).toBeDefined();
        expect(screen.getByText(/Test Chart failed to render/i)).toBeDefined();
        expect(screen.getByText(/Deliberate test explosion/i)).toBeDefined();
    });
    it('renders children normally when no error occurs', () => {
        render(_jsx(ChartErrorBoundary, { chartName: "Good Chart", children: _jsx(RendersOk, {}) }));
        expect(screen.getByTestId('healthy-chart')).toBeDefined();
        expect(screen.queryByRole('alert')).toBeNull();
    });
    it('shows a Retry button in the error state', () => {
        render(_jsx(ChartErrorBoundary, { chartName: "Broken Chart", children: _jsx(AlwaysCrashes, {}) }));
        const retryBtn = screen.getByRole('button', { name: /retry/i });
        expect(retryBtn).toBeDefined();
    });
    it('logs a structured diagnostic to console.error', () => {
        const spy = vi.spyOn(console, 'error').mockImplementation(() => { });
        render(_jsx(ChartErrorBoundary, { chartName: "Logged Chart", children: _jsx(AlwaysCrashes, {}) }));
        // Should have called console.error with our structured message.
        const calls = spy.mock.calls.map((c) => String(c[0]));
        const hasOurLog = calls.some((msg) => msg.includes('[ChartErrorBoundary]') && msg.includes('Logged Chart'));
        expect(hasOurLog).toBe(true);
        spy.mockRestore();
    });
    it('does not propagate the error to parent components', () => {
        // If the boundary is working, this render should not throw.
        expect(() => {
            render(_jsxs("div", { "data-testid": "parent", children: [_jsx(ChartErrorBoundary, { chartName: "Isolated Chart", children: _jsx(AlwaysCrashes, {}) }), _jsx("span", { "data-testid": "sibling", children: "I am still here" })] }));
        }).not.toThrow();
        // The sibling must still be in the DOM.
        expect(screen.getByTestId('sibling')).toBeDefined();
    });
    it('remounts the chart after Retry resets error state', () => {
        // Render a boundary wrapping a crashing child. After clicking Retry the
        // boundary should reset its hasError state. We verify the boundary itself
        // resets by checking that the alert disappears and a fresh child is mounted.
        // We render a *different* child after retry by lifting state to the wrapper.
        let shouldCrash = true;
        // Wrapper that lets us swap children between renders via a ref.
        function Wrapper() {
            const [crashed, setCrashed] = React.useState(true);
            // Expose the setter on the DOM node so the test can trigger it.
            return (_jsxs("div", { children: [_jsx(ChartErrorBoundary, { chartName: "Recovery Chart", children: crashed ? _jsx(AlwaysCrashes, {}) : _jsx("div", { "data-testid": "recovered", children: "Recovered" }) }), _jsx("button", { "data-testid": "swap", onClick: () => setCrashed(false), children: "swap" })] }));
        }
        render(_jsx(Wrapper, {}));
        // Error state is visible.
        expect(screen.getByRole('alert')).toBeDefined();
        // Swap the broken child for a healthy one, then click Retry.
        fireEvent.click(screen.getByTestId('swap'));
        fireEvent.click(screen.getByRole('button', { name: /retry/i }));
        // After retry the boundary should show the healthy child.
        expect(screen.getByTestId('recovered')).toBeDefined();
        expect(screen.queryByRole('alert')).toBeNull();
    });
});
