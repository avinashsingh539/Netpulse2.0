import React from 'react';
import * as echarts from 'echarts';
import { formatTime } from '../data/format';

export interface StateSegment {
  timestamp: number;
  status: 'online' | 'stale' | 'offline' | 'unknown';
  nextTimestamp?: number;
}

interface StateTimelineProps {
  data: StateSegment[];
  height?: number;
}

const STATUS_COLORS: Record<string, string> = {
  online: '#2FBF71',
  stale: '#F5A524',
  offline: '#F0524F',
  unknown: '#6B7789',
};

const StateTimeline: React.FC<StateTimelineProps> = ({ data, height = 100 }) => {
  const containerRef = React.createRef<HTMLDivElement>();

  React.useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    const chart = echarts.init(container, null, {
      renderer: 'canvas',
      width: container.clientWidth,
      height,
    });

    if (!data || data.length === 0) {
      chart.setOption({
        backgroundColor: 'transparent',
        animation: false,
        xAxis: { type: 'time', boundaryGap: [0, 0] },
        yAxis: { type: 'value', show: false },
        series: [],
      });
      return;
    }

    const maxTime = Math.max(...data.map((d) => d.timestamp));
    const minTime = Math.min(...data.map((d) => d.timestamp));

    // Build segments: each segment is [start, end, status]
    const segments = data.map((seg) => [
      seg.timestamp,
      seg.nextTimestamp || seg.timestamp + 60000,
      seg.status,
    ]);

    const option: echarts.EChartsOption = {
      tooltip: {
        trigger: 'axis' as const,
        formatter: (params: any) => {
          if (!params || params.length === 0) return '';
          const segment = params[0].data as [number, number, string];
          const status = segment[2];
          const color = STATUS_COLORS[status] || '#6B7789';
          const start = formatTime(segment[0], {
            hour12: false,
            hour: '2-digit',
            minute: '2-digit',
          });
          const end = formatTime(segment[1], {
            hour12: false,
            hour: '2-digit',
            minute: '2-digit',
          });
          return `<div style="font-family: 'JetBrains Mono', monospace; font-size: 12px;"><div style="color: ${color}">${status.toUpperCase()}</div><div>${start} - ${end}</div></div>`;
        },
      },
      grid: { left: 40, right: 20, top: 10, bottom: 30, containLabel: true },
      xAxis: {
        type: 'time' as const,
        min: minTime,
        max: maxTime,
        axisLine: { lineStyle: { color: '#232C3A' } },
        axisLabel: {
          color: '#9AA6B8',
          fontSize: 10,
          formatter: (value: string | number) =>
            formatTime(Number(value), { hour12: false, hour: '2-digit', minute: '2-digit' }),
        },
        splitLine: { lineStyle: { color: 'rgba(35,44,58,0.3)' } },
      },
      yAxis: {
        type: 'category' as const,
        data: ['Status'],
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { show: false },
        splitLine: { show: false },
      },
      series: segments.map((seg) => ({
        type: 'custom',
        data: [seg],
        animation: false,
      })),
      backgroundColor: 'transparent',
      animation: false,
    };

    chart.setOption(option);

    const resizeObserver = new ResizeObserver(() => {
      if (chart) {
        chart.resize();
      }
    });
    resizeObserver.observe(container);

    return () => {
      resizeObserver.disconnect();
      chart.dispose();
    };
  }, [data, height]);

  return (
    <div ref={containerRef} className="w-full" style={{ height }}>
      <div className="echarts w-full h-full" />
    </div>
  );
};

export default StateTimeline;
