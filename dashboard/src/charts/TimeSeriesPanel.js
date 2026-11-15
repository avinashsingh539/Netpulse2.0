import { jsx as _jsx } from "react/jsx-runtime";
import React, { useRef, useEffect, useMemo } from 'react';
import * as echarts from 'echarts';
import { formatTime } from '../data/format';
const TimeSeriesPanel = ({ series, range, height = 300, thresholds = [], loading = false, error = null, emptyMessage = 'No data available', showLegend = false, }) => {
    // This ref is attached to the div that ECharts will own completely.
    const chartDivRef = useRef(null);
    const chartRef = useRef(null);
    const filteredSeries = useMemo(() => {
        return series.map((s) => {
            let data = s.data;
            if (range) {
                data = data.filter((p) => p.timestamp >= range.start && p.timestamp <= range.end);
            }
            return { ...s, data };
        });
    }, [series, range]);
    const option = useMemo(() => {
        let min = Infinity;
        let max = -Infinity;
        for (const s of filteredSeries) {
            for (const p of s.data) {
                if (p.value !== null && p.value !== undefined && Number.isFinite(p.value)) {
                    if (p.value < min)
                        min = p.value;
                    if (p.value > max)
                        max = p.value;
                }
            }
        }
        if (min === Infinity)
            min = 0;
        if (max === -Infinity)
            max = 100;
        const padding = (max - min) * 0.1 || 10;
        min -= padding;
        max += padding;
        const markLineData = thresholds.map((t) => ({
            yAxis: t.value,
            name: t.label,
            lineStyle: { type: 'dashed', color: t.color, width: 1 },
            label: { show: true, position: 'insideStartTop', color: t.color, fontSize: 10 },
        }));
        const seriesData = filteredSeries.map((s) => ({
            name: s.name,
            type: 'line',
            smooth: true,
            showSymbol: s.data.length <= 10,
            lineStyle: { width: 2, color: s.color },
            // ECharts time axis expects [timestamp_ms, value] pairs.
            data: s.data.map((p) => [p.timestamp, p.value]),
            connectNulls: false,
            animation: false,
            markLine: markLineData.length > 0 ? { data: markLineData } : undefined,
        }));
        return {
            tooltip: {
                trigger: 'axis',
                axisPointer: { type: 'cross' },
                backgroundColor: 'rgba(17, 23, 32, 0.95)',
                borderColor: 'rgba(35,44,58,0.5)',
                borderWidth: 1,
                textStyle: { color: '#E6EAF0', fontSize: 12 },
                position: 'top',
                formatter(params) {
                    if (!params || params.length === 0)
                        return '';
                    const ts = params[0].value[0];
                    const timeStr = formatTime(ts, {
                        hour12: false, hour: '2-digit', minute: '2-digit', second: '2-digit',
                    });
                    const parts = params.map((p) => {
                        const val = p.value[1];
                        const valStr = val == null ? '—' : Number(val).toFixed(2);
                        return (`<div style="color:${p.color};margin:2px 0">` +
                            `<span style="font-size:11px;font-weight:600">${p.seriesName}</span>` +
                            `: <span style="font-size:11px">${valStr}</span>` +
                            `</div>`);
                    });
                    return (`<div style="font-size:12px">` +
                        `<div style="color:#9AA6B8">${timeStr}</div>` +
                        parts.join('') +
                        `</div>`);
                },
            },
            grid: { left: 40, right: 30, top: 20, bottom: showLegend ? 50 : 40, containLabel: true },
            xAxis: {
                type: 'time',
                boundaryGap: [0, 0],
                // When range is provided, lock the axis so empty periods still show the frame.
                ...(range ? { min: range.start, max: range.end } : {}),
                axisLine: { lineStyle: { color: '#232C3A' } },
                axisLabel: {
                    color: '#9AA6B8',
                    fontSize: 11,
                    formatter: (value) => formatTime(Number(value), { hour12: false, hour: '2-digit', minute: '2-digit' }),
                },
                splitLine: { lineStyle: { color: 'rgba(35,44,58,0.5)' } },
            },
            yAxis: {
                type: 'value',
                min,
                max,
                axisLine: { lineStyle: { color: '#232C3A' } },
                axisLabel: { color: '#9AA6B8', fontSize: 11 },
                splitLine: { lineStyle: { color: 'rgba(35,44,58,0.5)' } },
            },
            series: seriesData,
            legend: {
                show: showLegend,
                data: series.map((s) => s.name),
                bottom: 0,
                itemWidth: 16,
                itemHeight: 2,
                textStyle: { color: '#9AA6B8' },
            },
            backgroundColor: 'transparent',
            animation: false,
        };
    }, [filteredSeries, thresholds, showLegend, range, series]);
    // Initialize ECharts once when the div mounts. Dispose only when the
    // component unmounts. Use a separate effect for option updates so that
    // the chart instance is reused across data refreshes.
    useEffect(() => {
        const div = chartDivRef.current;
        if (!div)
            return;
        const chart = echarts.init(div, null, {
            renderer: 'canvas',
            width: 'auto',
            height,
        });
        chartRef.current = chart;
        const ro = new ResizeObserver(() => chartRef.current?.resize());
        ro.observe(div);
        return () => {
            ro.disconnect();
            chart.dispose();
            chartRef.current = null;
        };
        // height is intentionally excluded: changing height recreates the chart
        // which is acceptable (height is static in practice).
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [height]);
    // Update the chart option whenever data or range changes without
    // recreating the ECharts instance.
    useEffect(() => {
        if (!chartRef.current || loading || error)
            return;
        chartRef.current.setOption(option, true);
        chartRef.current.resize();
    }, [option, loading, error]);
    if (loading) {
        return (_jsx("div", { className: "w-full flex items-center justify-center text-xs text-[#6B7789]", style: { height }, children: "Loading chart\u2026" }));
    }
    if (error) {
        return (_jsx("div", { className: "w-full flex items-center justify-center text-xs text-[#F0524F]", style: { height }, children: error }));
    }
    // Check if there are any data points at all (before range filtering) to show
    // the correct empty state. If data exists but is all outside the window,
    // the chart still renders with empty axes (correct behaviour).
    const hasAnyData = series.some((s) => s.data.some((p) => p.value !== null && p.value !== undefined && Number.isFinite(p.value)));
    if (!hasAnyData) {
        return (_jsx("div", { className: "w-full flex items-center justify-center text-xs text-[#6B7789]", style: { height }, children: emptyMessage }));
    }
    // ECharts owns this div completely — no children, no extra wrappers.
    return _jsx("div", { ref: chartDivRef, className: "w-full", style: { height } });
};
export default TimeSeriesPanel;
