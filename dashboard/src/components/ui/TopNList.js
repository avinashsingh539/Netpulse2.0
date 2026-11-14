import { jsx as _jsx, jsxs as _jsxs } from "react/jsx-runtime";
import React from 'react';
import { formatMetricValue } from '../../data/metrics';
export const TopNList = ({ title, items, metricId, limit = 5, sortDesc = true, color, }) => {
    const sortedItems = [...items]
        .sort((a, b) => (sortDesc ? b.value - a.value : a.value - b.value))
        .slice(0, limit);
    const maxValue = sortedItems.length > 0 ? Math.max(...sortedItems.map((i) => i.value)) : 1;
    return (_jsxs("div", { className: "panel bg-[#111720] border border-[#232C3A] rounded-lg p-4", children: [_jsxs("div", { className: "flex items-center justify-between mb-4", children: [_jsx("h3", { className: "text-sm font-medium text-[#E6EAF0]", children: title }), _jsx("span", { className: "text-xs text-[#9AA6B8] font-mono", children: metricId })] }), _jsxs("div", { className: "space-y-2", children: [sortedItems.map((item, index) => {
                        const barWidth = (item.value / maxValue) * 100;
                        const isCritical = item.value > 80;
                        const isWarning = item.value > 60;
                        const barColor = color || (isCritical ? '#F0524F' : isWarning ? '#F5A524' : '#5B8DEF');
                        return (_jsxs("div", { className: "flex items-center gap-3", children: [_jsxs("span", { className: "w-8 text-xs font-mono text-[#9AA6B8]", children: [index + 1, "."] }), _jsx("span", { className: "flex-1 text-xs text-[#E6EAF0] truncate", children: item.hostname }), _jsx("div", { className: "w-24 bg-[#161D28] rounded h-2 overflow-hidden", children: _jsx("div", { className: "h-full", style: { width: barWidth + '%', backgroundColor: barColor } }) }), _jsx("span", { className: "w-16 text-xs font-mono tabular-nums text-[#E6EAF0]", children: formatMetricValue(item.value, item.unit) }), _jsx("span", { className: "text-[10px] font-mono uppercase tracking-wider " +
                                        (item.status === 'online' ? 'text-[#2FBF71]' :
                                            item.status === 'stale' ? 'text-[#F5A524]' :
                                                'text-[#F0524F]'), children: item.status })] }, item.hostId));
                    }), sortedItems.length === 0 && (_jsx("div", { className: "text-center py-4 text-xs text-[#6B7789]", children: "No data available" }))] })] }));
};
export default TopNList;
