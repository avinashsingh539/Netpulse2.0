import React from 'react';
import { formatMetricValue } from '../../data/metrics';
import type { MetricId, MetricUnit } from '../../data/types';

interface TopNItem {
  hostId: string;
  hostname: string;
  value: number;
  unit: MetricUnit;
  metricId: MetricId;
  status: 'online' | 'stale' | 'offline' | 'unknown';
}

interface TopNListProps {
  title: string;
  items: TopNItem[];
  metricId: MetricId;
  limit?: number;
  sortDesc?: boolean;
  color?: string;
}

export const TopNList: React.FC<TopNListProps> = ({
  title,
  items,
  metricId,
  limit = 5,
  sortDesc = true,
  color,
}) => {
  const sortedItems = [...items]
    .sort((a, b) => (sortDesc ? b.value - a.value : a.value - b.value))
    .slice(0, limit);

  const maxValue = sortedItems.length > 0 ? Math.max(...sortedItems.map((i) => i.value)) : 1;

  return (
    <div className="panel bg-[#111720] border border-[#232C3A] rounded-lg p-4">
      <div className="flex items-center justify-between mb-4">
        <h3 className="text-sm font-medium text-[#E6EAF0]">{title}</h3>
        <span className="text-xs text-[#9AA6B8] font-mono">{metricId}</span>
      </div>
      <div className="space-y-2">
        {sortedItems.map((item, index) => {
          const barWidth = (item.value / maxValue) * 100;
          const isCritical = item.value > 80;
          const isWarning = item.value > 60;
          const barColor = color || (isCritical ? '#F0524F' : isWarning ? '#F5A524' : '#5B8DEF');

          return (
            <div key={item.hostId} className="flex items-center gap-3">
              <span className="w-8 text-xs font-mono text-[#9AA6B8]">{index + 1}.</span>
              <span className="flex-1 text-xs text-[#E6EAF0] truncate">{item.hostname}</span>
              <div className="w-24 bg-[#161D28] rounded h-2 overflow-hidden">
                <div
                  className="h-full"
                  style={{ width: barWidth + '%', backgroundColor: barColor }}
                />
              </div>
              <span className="w-16 text-xs font-mono tabular-nums text-[#E6EAF0]">
                {formatMetricValue(item.value, item.unit)}
              </span>
              <span
                className={"text-[10px] font-mono uppercase tracking-wider " +
                  (item.status === 'online' ? 'text-[#2FBF71]' :
                   item.status === 'stale' ? 'text-[#F5A524]' :
                   'text-[#F0524F]')}
              >
                {item.status}
              </span>
            </div>
          );
        })}
        {sortedItems.length === 0 && (
          <div className="text-center py-4 text-xs text-[#6B7789]">No data available</div>
        )}
      </div>
    </div>
  );
};

export default TopNList;
