import React, { useRef, useEffect } from 'react';
import * as echarts from 'echarts';

export interface EChartProps {
  options: echarts.EChartsOption;
  width?: number;
  height?: number;
  group?: string;
}

export const EChart: React.FC<EChartProps> = ({
  options,
  width = 600,
  height = 400,
  group = 'netpulse',
}) => {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<echarts.ECharts | null>(null);
  const destroyRef = useRef(false);
  const groupMap = useRef(new Map<string, echarts.ECharts>());
  const resizeObserverRef = useRef<ResizeObserver | null>(null);

  useEffect(() => {
    if (destroyRef.current) return;

    const container = containerRef.current;
    if (!container) return;

    if (groupMap.current.has(group)) {
      chartRef.current = groupMap.current.get(group)!;
      chartRef.current.setOption(options, true);
    } else {
      chartRef.current = echarts.init(container, null, {
        renderer: 'canvas',
        width,
        height,
      });
      groupMap.current.set(group, chartRef.current);
    }

    chartRef.current.setOption(options, true);

    return () => {
      destroyRef.current = true;
      if (chartRef.current) {
        chartRef.current.dispose();
        chartRef.current = null;
      }
      groupMap.current.delete(group);
      if (resizeObserverRef.current) {
        resizeObserverRef.current.disconnect();
        resizeObserverRef.current = null;
      }
    };
  }, [options, width, height, group]);

  return (
    <div
      ref={containerRef}
      className="echarts"
      style={{ width, height } as React.CSSProperties}
    />
  );
};

export default EChart;

