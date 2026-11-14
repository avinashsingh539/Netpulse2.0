import { jsx as _jsx } from "react/jsx-runtime";
import React from 'react';
import TimeSeriesPanel from './TimeSeriesPanel';
import { METRIC_IDS } from '../data/types';
import { METRIC_COLORS } from '../data/metrics';
const LatencyChart = ({ data, height = 200 }) => {
    const series = [
        {
            name: METRIC_IDS.PROBE_LATENCY,
            data: data.map((p) => ({ timestamp: p.timestamp, value: p.value })),
            color: METRIC_COLORS[METRIC_IDS.PROBE_LATENCY] || '#EC4899',
            metricId: METRIC_IDS.PROBE_LATENCY,
        },
    ];
    return (_jsx(TimeSeriesPanel, { series: series, height: height, emptyMessage: "No latency data available" }));
};
export default LatencyChart;
