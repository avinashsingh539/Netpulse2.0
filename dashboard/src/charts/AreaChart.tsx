import React from 'react';
import TimeSeriesPanel from './TimeSeriesPanel';
import { METRIC_DISPLAY_NAMES, type MetricId } from '../data/types';
import { METRIC_COLORS } from '../data/metrics';

interface AreaChartProps {
  metricId: MetricId;
  data: { timestamp: number; value: number }[];
  height?: number;
  warningThreshold?: number;
  criticalThreshold?: number;
  color?: string;
}

const AreaChart: React.FC<AreaChartProps> = ({
  metricId,
  data,
  height = 200,
  warningThreshold,
  criticalThreshold,
  color,
}) => {
  const series = [
    {
      name: METRIC_DISPLAY_NAMES[metricId] || metricId,
      data: data.map((p) => ({ timestamp: p.timestamp, value: p.value })),
      color: color || METRIC_COLORS[metricId] || '#5B8DEF',
      metricId,
    },
  ];

  const thresholds = [];
  if (warningThreshold) {
    thresholds.push({ value: warningThreshold, label: 'Warning', color: '#F5A524' });
  }
  if (criticalThreshold) {
    thresholds.push({ value: criticalThreshold, label: 'Critical', color: '#F0524F' });
  }

  return (
    <TimeSeriesPanel
      series={series}
      thresholds={thresholds}
      height={height}
      emptyMessage="No metric data available"
    />
  );
};

export default AreaChart;
