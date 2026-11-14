import { jsx as _jsx } from "react/jsx-runtime";
/**
 * CpuHeatmap unit tests.
 *
 * These tests verify the chart OPTION produced by CpuHeatmap — specifically
 * that both axes are `type: "category"` so ECharts never throws the
 * "Heatmap on cartesian must have two category axes" error.
 *
 * ECharts cannot render in jsdom (no canvas), so we intercept the
 * `setOption` call and inspect the option object directly.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render } from '@testing-library/react';
import React from 'react';
// ── Capture the option passed to chart.setOption ─────────────────────────
let capturedOption = null;
let initCallCount = 0;
vi.mock('echarts', () => {
    const mockChart = {
        setOption: vi.fn((opt) => { capturedOption = opt; }),
        resize: vi.fn(),
        dispose: vi.fn(),
    };
    return {
        init: vi.fn(() => { initCallCount++; return mockChart; }),
    };
});
// ResizeObserver is not in jsdom
global.ResizeObserver = class {
    observe() { }
    unobserve() { }
    disconnect() { }
};
import CpuHeatmap from './CpuHeatmap';
function makePoint(timestamp, core, value) {
    return { timestamp, core, value };
}
describe('CpuHeatmap', () => {
    beforeEach(() => {
        capturedOption = null;
        initCallCount = 0;
    });
    afterEach(() => {
        vi.clearAllMocks();
    });
    it('configures xAxis as type:category', () => {
        const data = [
            makePoint(1_700_000_000_000, 0, 42),
            makePoint(1_700_000_005_000, 0, 55),
        ];
        const container = document.createElement('div');
        Object.defineProperty(container, 'clientWidth', { value: 800 });
        // jsdom won't mount a ref automatically, so render into the document.
        document.body.appendChild(container);
        render(_jsx(CpuHeatmap, { data: data, height: 200 }));
        expect(capturedOption).not.toBeNull();
        const xAxis = capturedOption.xAxis;
        expect(xAxis.type).toBe('category');
    });
    it('configures yAxis as type:category', () => {
        const data = [makePoint(1_700_000_000_000, 0, 10), makePoint(1_700_000_000_000, 1, 20)];
        render(_jsx(CpuHeatmap, { data: data, height: 200 }));
        expect(capturedOption).not.toBeNull();
        const yAxis = capturedOption.yAxis;
        expect(yAxis.type).toBe('category');
    });
    it('xAxis.data are human-readable time labels, not raw epoch numbers', () => {
        const ts = 1_700_000_000_000;
        const data = [makePoint(ts, 0, 50)];
        render(_jsx(CpuHeatmap, { data: data, height: 200 }));
        expect(capturedOption).not.toBeNull();
        const labels = capturedOption.xAxis.data;
        expect(labels.length).toBe(1);
        // Must be a string timestamp label, not a number
        expect(typeof labels[0]).toBe('string');
        expect(Number.isNaN(Number(labels[0]))).toBe(true); // "14:13:20" is NaN as a number
    });
    it('yAxis.data contains Core N labels for each core', () => {
        const ts = 1_700_000_000_000;
        const data = [
            makePoint(ts, 0, 10),
            makePoint(ts, 1, 20),
            makePoint(ts, 3, 30), // non-contiguous core
        ];
        render(_jsx(CpuHeatmap, { data: data, height: 200 }));
        expect(capturedOption).not.toBeNull();
        const yLabels = capturedOption.yAxis.data;
        expect(yLabels).toContain('Core 0');
        expect(yLabels).toContain('Core 1');
        expect(yLabels).toContain('Core 3');
        expect(yLabels).not.toContain('Core 2'); // was not in data
    });
    it('series data uses [xIndex, yIndex, value] triples, not raw timestamps', () => {
        const ts0 = 1_700_000_000_000;
        const ts1 = 1_700_000_005_000;
        const data = [
            makePoint(ts0, 0, 42),
            makePoint(ts1, 1, 77),
        ];
        render(_jsx(CpuHeatmap, { data: data, height: 200 }));
        expect(capturedOption).not.toBeNull();
        const seriesData = capturedOption.series[0].data;
        expect(seriesData.length).toBe(2);
        // First point: xIndex=0 (first timestamp), yIndex=0 (Core 0), value=42
        expect(seriesData[0]).toEqual([0, 0, 42]);
        // Second point: xIndex=1 (second timestamp), yIndex=1 (Core 1), value=77
        expect(seriesData[1]).toEqual([1, 1, 77]);
    });
    it('filters out points with null/NaN/negative values', () => {
        const ts = 1_700_000_000_000;
        const data = [
            makePoint(ts, 0, 50), // valid
            { timestamp: ts, core: 1, value: NaN }, // invalid
            { timestamp: ts, core: 2, value: null }, // invalid
        ];
        render(_jsx(CpuHeatmap, { data: data, height: 200 }));
        // Only the valid point should render
        expect(capturedOption).not.toBeNull();
        expect(capturedOption.series[0].data.length).toBe(1);
    });
    it('clamps values > 100 to 100', () => {
        const data = [makePoint(1_700_000_000_000, 0, 150)];
        render(_jsx(CpuHeatmap, { data: data, height: 200 }));
        const seriesData = capturedOption.series[0].data;
        expect(seriesData[0][2]).toBe(100);
    });
    it('clamps negative values to 0', () => {
        const data = [makePoint(1_700_000_000_000, 0, -5)];
        render(_jsx(CpuHeatmap, { data: data, height: 200 }));
        const seriesData = capturedOption.series[0].data;
        expect(seriesData[0][2]).toBe(0);
    });
    it('renders nothing (no setOption call) when data is empty', () => {
        render(_jsx(CpuHeatmap, { data: [], height: 200 }));
        expect(capturedOption).toBeNull();
        expect(initCallCount).toBe(0);
    });
    it('handles a single core correctly', () => {
        const data = [
            makePoint(1_700_000_000_000, 0, 30),
            makePoint(1_700_000_005_000, 0, 60),
        ];
        render(_jsx(CpuHeatmap, { data: data, height: 200 }));
        expect(capturedOption.yAxis.data).toEqual(['Core 0']);
        expect(capturedOption.series[0].data.length).toBe(2);
    });
    it('deduplicates identical timestamps', () => {
        const ts = 1_700_000_000_000;
        const data = [
            makePoint(ts, 0, 30),
            makePoint(ts, 1, 60), // same timestamp, different core
        ];
        render(_jsx(CpuHeatmap, { data: data, height: 200 }));
        // Both map to xIndex=0 (same timestamp category)
        const xLabels = capturedOption.xAxis.data;
        expect(xLabels.length).toBe(1);
        const seriesData = capturedOption.series[0].data;
        expect(seriesData[0][0]).toBe(0); // xIndex 0
        expect(seriesData[1][0]).toBe(0); // xIndex 0 (same slot)
    });
    it('series type is heatmap', () => {
        const data = [makePoint(1_700_000_000_000, 0, 50)];
        render(_jsx(CpuHeatmap, { data: data, height: 200 }));
        expect(capturedOption.series[0].type).toBe('heatmap');
    });
});
