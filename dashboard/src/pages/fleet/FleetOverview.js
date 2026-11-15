import { jsx as _jsx, jsxs as _jsxs } from "react/jsx-runtime";
import React, { useState, useEffect } from 'react';
import { useFleetSummary, useHosts, useSubnets } from '../../data/api/hooks';
import { deriveFleetHealth, healthScoreColor } from '../../data/health';
import TimeSeriesPanel from '../../charts/TimeSeriesPanel';
import KPICard from '../../components/ui/KPICard';
import { StatusPill } from '../../components/ui/StatusPill';
import { HealthRing } from '../../components/ui/HealthRing';
import { ErrorState, LoadingState } from '../../components/ui/states';
import { METRIC_COLORS, METRIC_DISPLAY_NAMES } from '../../data/metrics';
import { METRIC_IDS } from '../../data/types';
import { formatTime } from '../../data/format';
const KEY_METRICS = [
    METRIC_IDS.CPU_TOTAL,
    METRIC_IDS.MEM_USED_PCT,
    METRIC_IDS.DISK_USED_PCT,
    METRIC_IDS.NET_RX,
    METRIC_IDS.NET_TX,
    METRIC_IDS.PROBE_LATENCY,
];
export const FleetOverview = () => {
    const { isLoading: fleetLoading, error: fleetError } = useFleetSummary();
    const { data: hosts, isLoading: hostsLoading } = useHosts();
    const { data: subnets, isLoading: subnetsLoading } = useSubnets();
    const [lastUpdate, setLastUpdate] = useState(null);
    const [hostMetrics, setHostMetrics] = useState(new Map());
    const hostList = hosts || [];
    useEffect(() => {
        if (!fleetLoading && !hostsLoading && !subnetsLoading) {
            setLastUpdate(new Date());
        }
    }, [fleetLoading, hostsLoading, subnetsLoading]);
    useEffect(() => {
        if (!hostList)
            return;
        let mounted = true;
        const metricsMap = new Map();
        async function loadMetrics() {
            for (const host of hostList) {
                const latest = {};
                for (const metricId of KEY_METRICS) {
                    try {
                        const res = await fetch(`/api/v2/hosts/${host.host_id}/metrics?metric_id=${metricId}&limit=1`);
                        if (res.ok) {
                            const data = await res.json();
                            const points = data.points || [];
                            if (points.length > 0) {
                                latest[metricId] = points[points.length - 1].value;
                            }
                        }
                    }
                    catch {
                        // Skip failed metric fetches
                    }
                }
                metricsMap.set(host.host_id, latest);
            }
            if (mounted)
                setHostMetrics(metricsMap);
        }
        loadMetrics();
        return () => { mounted = false; };
    }, [hostList]);
    const isLoading = fleetLoading || hostsLoading || subnetsLoading;
    if (isLoading) {
        return _jsx(LoadingState, { label: "Loading fleet data..." });
    }
    if (fleetError) {
        return _jsx(ErrorState, { title: "Failed to load fleet data", onRetry: () => window.location.reload() });
    }
    const fleetHealth = deriveFleetHealth(hostList);
    const now = Date.now();
    const from = now - 300000;
    const buildSeries = (metricId) => {
        const points = hostList.map((h) => {
            const m = hostMetrics.get(h.host_id);
            const latest = m?.[metricId];
            return latest !== null && latest !== undefined
                ? [{ timestamp: now, value: latest }]
                : [];
        }).flat();
        return {
            name: METRIC_DISPLAY_NAMES[metricId],
            data: points,
            color: METRIC_COLORS[metricId],
        };
    };
    const cpuSeries = buildSeries(METRIC_IDS.CPU_TOTAL);
    const memSeries = buildSeries(METRIC_IDS.MEM_USED_PCT);
    const diskSeries = buildSeries(METRIC_IDS.DISK_USED_PCT);
    const rxSeries = buildSeries(METRIC_IDS.NET_RX);
    const txSeries = buildSeries(METRIC_IDS.NET_TX);
    const latencySeries = buildSeries(METRIC_IDS.PROBE_LATENCY);
    const lossSeries = buildSeries(METRIC_IDS.PROBE_LOSS);
    const cpuThresholds = [
        { value: 80, label: 'Warn', color: '#F5A524' },
        { value: 95, label: 'Crit', color: '#F0524F' },
    ];
    const tableData = hostList.map((h) => ({
        hostname: h.hostname,
        ipAddress: h.last_ip || 'â€”',
        subnetId: h.subnet_id || 'â€”',
        status: h.status || 'unknown',
        cpu: h.cpu ?? 0,
        mem: h.mem ?? 0,
        disk: h.disk ?? 0,
        latency: h.latency ?? 0,
        lastSeen: h.last_seen ?? now,
    }));
    return (_jsxs("div", { className: "space-y-6", children: [_jsxs("div", { className: "flex flex-col lg:flex-row lg:items-center justify-between gap-4", children: [_jsxs("div", { children: [_jsx("h1", { className: "text-2xl font-bold text-[#E6EAF0]", children: "Fleet Overview" }), _jsxs("p", { className: "text-[#9AA6B8] text-sm", children: ["Real-time infrastructure health across ", subnets?.length || 0, " subnets, ", hostList.length, " hosts"] }), _jsxs("p", { className: "text-[10px] text-[#6B7789] mt-1", children: ["Last updated: ", lastUpdate ? formatTime(lastUpdate.getTime()) : 'â€”'] })] }), _jsx("div", { className: "flex items-center gap-3", children: _jsx("span", { className: "px-2 py-1 rounded text-[10px] bg-[#2FBF71]/20 text-[#2FBF71] border border-[#2FBF71]/30", children: "Live data" }) })] }), _jsxs("div", { className: "grid grid-cols-1 md:grid-cols-2 lg:grid-cols-6 gap-4", children: [_jsx(KPICard, { value: { label: 'Total Hosts', value: fleetHealth.total.toString(), color: '#5B8DEF' } }), _jsx(KPICard, { value: { label: 'Online Hosts', value: fleetHealth.online.toString(), color: '#2FBF71' } }), _jsx(KPICard, { value: { label: 'Warning Hosts', value: fleetHealth.stale.toString(), color: '#F5A524' } }), _jsx(KPICard, { value: { label: 'Critical Hosts', value: fleetHealth.offline.toString(), color: '#F0524F' } }), _jsx(KPICard, { value: { label: 'Offline Hosts', value: fleetHealth.unknown.toString(), color: '#6B7789' } }), _jsx(KPICard, { value: { label: 'Fleet Health', value: (fleetHealth.healthScore ?? 0).toString(), unit: '/100', color: healthScoreColor(fleetHealth.healthScore ?? 0) } })] }), _jsxs("div", { className: "grid grid-cols-1 lg:grid-cols-3 gap-4", children: [_jsxs("div", { className: "panel bg-[#111720] border border-[#232C3A] rounded-lg p-4", children: [_jsx("h3", { className: "text-sm font-medium text-[#E6EAF0] mb-4", children: "Fleet Health Distribution" }), _jsxs("div", { className: "flex items-center justify-between", children: [_jsxs("div", { className: "text-center", children: [_jsx(HealthRing, { score: fleetHealth.healthScore ?? 0, size: 80 }), _jsxs("div", { className: "mt-2", children: [_jsx("div", { className: "text-2xl font-mono font-bold text-[#E6EAF0]", children: fleetHealth.healthScore ?? 0 }), _jsx("div", { className: "text-[10px] text-[#9AA6B8]", children: "Health Score" })] })] }), _jsxs("div", { className: "space-y-2", children: [_jsxs("div", { className: "flex items-center gap-2", children: [_jsx("span", { className: "w-3 h-3 rounded-full bg-[#2FBF71]" }), _jsx("span", { className: "text-xs text-[#E6EAF0]", children: "Healthy" }), _jsx("span", { className: "text-xs font-mono text-[#2FBF71] ml-auto", children: fleetHealth.online })] }), _jsxs("div", { className: "flex items-center gap-2", children: [_jsx("span", { className: "w-3 h-3 rounded-full bg-[#F5A524]" }), _jsx("span", { className: "text-xs text-[#E6EAF0]", children: "Warning" }), _jsx("span", { className: "text-xs font-mono text-[#F5A524] ml-auto", children: fleetHealth.stale })] }), _jsxs("div", { className: "flex items-center gap-2", children: [_jsx("span", { className: "w-3 h-3 rounded-full bg-[#F0524F]" }), _jsx("span", { className: "text-xs text-[#E6EAF0]", children: "Critical" }), _jsx("span", { className: "text-xs font-mono text-[#F0524F] ml-auto", children: fleetHealth.offline })] }), _jsxs("div", { className: "flex items-center gap-2", children: [_jsx("span", { className: "w-3 h-3 rounded-full bg-[#6B7789]" }), _jsx("span", { className: "text-xs text-[#E6EAF0]", children: "Offline" }), _jsx("span", { className: "text-xs font-mono text-[#6B7789] ml-auto", children: fleetHealth.unknown })] })] })] })] }), _jsx(TimeSeriesPanel, { series: [cpuSeries], height: 220, thresholds: cpuThresholds, range: { start: from, end: now } }), _jsx(TimeSeriesPanel, { series: [memSeries], height: 220, thresholds: cpuThresholds, range: { start: from, end: now } })] }), _jsxs("div", { className: "grid grid-cols-1 lg:grid-cols-4 gap-4", children: [_jsx(TimeSeriesPanel, { series: [diskSeries], height: 220, thresholds: cpuThresholds, range: { start: from, end: now } }), _jsx(TimeSeriesPanel, { series: [rxSeries, txSeries], height: 220, range: { start: from, end: now } }), _jsx(TimeSeriesPanel, { series: [latencySeries], height: 220, thresholds: [{ value: 50, label: 'Warn', color: '#F5A524' }, { value: 150, label: 'Crit', color: '#F0524F' }], range: { start: from, end: now } }), _jsx(TimeSeriesPanel, { series: [lossSeries], height: 220, thresholds: [{ value: 2, label: 'Warn', color: '#F5A524' }, { value: 10, label: 'Crit', color: '#F0524F' }], range: { start: from, end: now } })] }), _jsxs("div", { className: "grid grid-cols-1 lg:grid-cols-3 gap-4", children: [_jsxs("div", { className: "panel bg-[#111720] border border-[#232C3A] rounded-lg p-4", children: [_jsxs("div", { className: "flex items-center justify-between mb-4", children: [_jsx("h3", { className: "text-sm font-medium text-[#E6EAF0]", children: "Subnet Summary" }), _jsx("span", { className: "text-xs text-[#9AA6B8]", children: "Click to drill down" })] }), _jsx("div", { className: "overflow-x-auto", children: _jsxs("table", { className: "w-full text-sm", children: [_jsx("thead", { children: _jsxs("tr", { className: "border-b border-[#232C3A]", children: [_jsx("th", { className: "px-3 py-2 text-left text-[#9AA6B8] uppercase", children: "Subnet" }), _jsx("th", { className: "px-3 py-2 text-left text-[#9AA6B8] uppercase", children: "CIDR" }), _jsx("th", { className: "px-3 py-2 text-right text-[#9AA6B8] uppercase", children: "Hosts" }), _jsx("th", { className: "px-3 py-2 text-right text-[#9AA6B8] uppercase", children: "Health" })] }) }), _jsx("tbody", { children: subnets?.map((subnet) => (_jsxs("tr", { className: "border-b border-[#161D28] hover:bg-[#1B2433] cursor-pointer transition-colors", children: [_jsx("td", { className: "px-3 py-2 text-[#E6EAF0]", children: subnet.name }), _jsx("td", { className: "px-3 py-2 text-[#E6EAF0] font-mono", children: subnet.cidr }), _jsx("td", { className: "px-3 py-2 text-right text-[#E6EAF0]", children: "0" }), _jsxs("td", { className: "px-3 py-2 text-right", children: [_jsx(HealthRing, { score: 0, size: 24 }), _jsx("span", { className: "ml-1 text-xs font-mono", children: "0" })] })] }, subnet.id))) || [] })] }) })] }), _jsxs("div", { className: "panel bg-[#111720] border border-[#232C3A] rounded-lg p-4", children: [_jsxs("div", { className: "flex items-center justify-between mb-4", children: [_jsx("h3", { className: "text-sm font-medium text-[#E6EAF0]", children: "Host Inventory" }), _jsxs("span", { className: "text-xs text-[#9AA6B8]", children: [hostList.length, " hosts"] })] }), _jsx("div", { className: "overflow-x-auto", children: _jsxs("table", { className: "w-full text-sm", children: [_jsx("thead", { children: _jsxs("tr", { className: "border-b border-[#232C3A]", children: [_jsx("th", { className: "px-3 py-2 text-left text-[#9AA6B8] uppercase", children: "Hostname" }), _jsx("th", { className: "px-3 py-2 text-left text-[#9AA6B8] uppercase", children: "IP" }), _jsx("th", { className: "px-3 py-2 text-left text-[#9AA6B8] uppercase", children: "Subnet" }), _jsx("th", { className: "px-3 py-2 text-center text-[#9AA6B8] uppercase", children: "Status" }), _jsx("th", { className: "px-3 py-2 text-right text-[#9AA6B8] uppercase", children: "CPU" }), _jsx("th", { className: "px-3 py-2 text-right text-[#9AA6B8] uppercase", children: "Mem" })] }) }), _jsx("tbody", { children: tableData.slice(0, 10).map((row) => (_jsxs("tr", { className: "border-b border-[#161D28]", children: [_jsx("td", { className: "px-3 py-2 text-[#E6EAF0] font-mono", children: row.hostname }), _jsx("td", { className: "px-3 py-2 text-[#E6EAF0] font-mono", children: row.ipAddress }), _jsx("td", { className: "px-3 py-2 text-[#E6EAF0] font-mono text-xs", children: row.subnetId }), _jsx("td", { className: "px-3 py-2 text-center", children: _jsx(StatusPill, { status: row.status, size: "sm" }) }), _jsxs("td", { className: "px-3 py-2 text-right text-[#E6EAF0] font-mono text-xs", children: [row.cpu.toFixed(0), "%"] }), _jsxs("td", { className: "px-3 py-2 text-right text-[#E6EAF0] font-mono text-xs", children: [row.mem.toFixed(0), "%"] })] }, row.hostname))) })] }) })] })] })] }));
};
export default FleetOverview;
