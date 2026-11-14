import React from 'react';
import TimeSeriesPanel from './TimeSeriesPanel';
import { METRIC_IDS } from '../data/types';
import { METRIC_COLORS } from '../data/metrics';

interface NetworkMirroredChartProps {
  rxData: { timestamp: number; value: number }[];
  txData: { timestamp: number; value: number }[];
  height?: number;
}

const NetworkMirroredChart: React.FC<NetworkMirroredChartProps> = ({ rxData, txData, height = 200 }) => {
  const series = [
    {
      name: 'RX',
      data: rxData.map((p) => ({ timestamp: p.timestamp, value: p.value })),
      color: METRIC_COLORS[METRIC_IDS.NET_RX] || '#38BDF8',
      metricId: METRIC_IDS.NET_RX,
    },
    {
      name: 'TX',
      data: txData.map((p) => ({ timestamp: p.timestamp, value: p.value })),
      color: METRIC_COLORS[METRIC_IDS.NET_TX] || '#2DD4BF',
      metricId: METRIC_IDS.NET_TX,
    },
  ];

  return (
    <TimeSeriesPanel
      series={series}
      height={height}
      showLegend={true}
      emptyMessage="No network data available"
    />
  );
};

export default NetworkMirroredChart;
