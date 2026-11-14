import React from 'react';
import TimeSeriesPanel from './TimeSeriesPanel';
import { METRIC_IDS } from '../data/types';
import { METRIC_COLORS } from '../data/metrics';

interface PacketLossChartProps {
  data: { timestamp: number; value: number }[];
  height?: number;
}

const PacketLossChart: React.FC<PacketLossChartProps> = ({ data, height = 200 }) => {
  const series = [
    {
      name: METRIC_IDS.PROBE_LOSS,
      data: data.map((p) => ({ timestamp: p.timestamp, value: p.value })),
      color: METRIC_COLORS[METRIC_IDS.PROBE_LOSS] || '#FBBF24',
      metricId: METRIC_IDS.PROBE_LOSS,
    },
  ];

  return (
    <TimeSeriesPanel
      series={series}
      height={height}
      emptyMessage="No packet loss data available"
    />
  );
};

export default PacketLossChart;
