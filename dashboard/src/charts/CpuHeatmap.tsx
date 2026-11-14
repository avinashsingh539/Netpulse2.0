import React from 'react';
import * as echarts from 'echarts';

interface CpuHeatmapPoint {
  timestamp: number;
  core: number;
  value: number;
}

interface CpuHeatmapProps {
  data: CpuHeatmapPoint[];
  height?: number;
}

/**
 * Per-core CPU heatmap.
 *
 * ECharts heatmap on a Cartesian grid requires BOTH axes to be `type:
 * "category"` — it does not support a time axis as x-axis.  Data must be
 * supplied as [xCategoryIndex, yCategoryIndex, value] triples that reference
 * positions within those category arrays.
 */
const CpuHeatmap: React.FC<CpuHeatmapProps> = ({ data, height = 200 }) => {
  const containerRef = React.useRef<HTMLDivElement>(null);
  const chartRef = React.useRef<echarts.ECharts | null>(null);

  React.useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    // Guard: need at least one valid point to render the chart.
    const validData = data.filter(
      (d) =>
        Number.isFinite(d.timestamp) &&
        Number.isFinite(d.core) &&
        d.core >= 0 &&
        Number.isFinite(d.value),
    );

    if (validData.length === 0) {
      // Nothing to render — dispose any stale chart instance and return.
      if (chartRef.current) {
        chartRef.current.dispose();
        chartRef.current = null;
      }
      return;
    }

    // ── Build category axes ──────────────────────────────────────────────
    // X-axis: deduplicated, sorted timestamps formatted as HH:MM:SS labels.
    const sortedTimestamps = [...new Set(validData.map((d) => d.timestamp))].sort(
      (a, b) => a - b,
    );
    const xCategories = sortedTimestamps.map((ts) => {
      const d = new Date(ts);
      return d.toLocaleTimeString(undefined, {
        hour12: false,
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
      });
    });

    // Y-axis: deduplicated, sorted core indices as "Core N" labels.
    const coreIndices = [...new Set(validData.map((d) => d.core))].sort((a, b) => a - b);
    const yCategories = coreIndices.map((c) => `Core ${c}`);

    // Build fast lookup maps so data-point construction is O(1).
    const tsToXIndex = new Map(sortedTimestamps.map((ts, i) => [ts, i]));
    const coreToYIndex = new Map(coreIndices.map((c, i) => [c, i]));

    // ECharts heatmap data: [xIndex, yIndex, value]
    const heatData: [number, number, number][] = validData.map((d) => [
      tsToXIndex.get(d.timestamp)!,
      coreToYIndex.get(d.core)!,
      // Clamp to [0, 100] to keep visualMap meaningful.
      Math.max(0, Math.min(100, d.value)),
    ]);

    // ── Initialise / reuse chart ─────────────────────────────────────────
    if (chartRef.current) {
      chartRef.current.dispose();
      chartRef.current = null;
    }

    chartRef.current = echarts.init(container, null, {
      renderer: 'canvas',
      width: container.clientWidth || undefined,
      height,
    });

    const option: echarts.EChartsOption = {
      backgroundColor: 'transparent',
      animation: false,
      tooltip: {
        trigger: 'item',
        backgroundColor: 'rgba(17,23,32,0.95)',
        borderColor: 'rgba(35,44,58,0.5)',
        borderWidth: 1,
        textStyle: { color: '#E6EAF0', fontSize: 12 },
        formatter: (params: any) => {
          const d = params.data as [number, number, number];
          const ts = sortedTimestamps[d[0]];
          const core = coreIndices[d[1]];
          const val = d[2];
          const timeStr = new Date(ts).toLocaleTimeString(undefined, {
            hour12: false,
            hour: '2-digit',
            minute: '2-digit',
            second: '2-digit',
          });
          return `<div style="font-size:12px"><b>Core ${core}</b><br/>${timeStr}<br/>CPU: <b>${val.toFixed(1)}%</b></div>`;
        },
      },
      grid: { left: 56, right: 20, top: 16, bottom: 48, containLabel: false },
      // Both axes MUST be category for a Cartesian heatmap.
      xAxis: {
        type: 'category',
        data: xCategories,
        axisLine: { lineStyle: { color: '#232C3A' } },
        axisLabel: {
          color: '#9AA6B8',
          fontSize: 9,
          rotate: xCategories.length > 8 ? 35 : 0,
          interval: Math.max(0, Math.floor(xCategories.length / 8) - 1),
        },
        splitLine: { show: false },
      },
      yAxis: {
        type: 'category',
        data: yCategories,
        axisLine: { lineStyle: { color: '#232C3A' } },
        axisLabel: { color: '#9AA6B8', fontSize: 10 },
        splitLine: { show: false },
      },
      visualMap: {
        min: 0,
        max: 100,
        calculable: false,
        show: true,
        orient: 'horizontal',
        left: 'center',
        bottom: 2,
        itemWidth: 14,
        itemHeight: 80,
        inRange: { color: ['#1e3a2f', '#2FBF71', '#F5A524', '#F0524F'] },
        textStyle: { color: '#9AA6B8', fontSize: 9 },
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        formatter: ((val: number) => `${val}%`) as any,
      },
      series: [
        {
          name: 'CPU per core',
          type: 'heatmap',
          data: heatData,
          emphasis: { itemStyle: { shadowBlur: 6, shadowColor: 'rgba(0,0,0,0.5)' } },
          animation: false,
        },
      ],
    };

    chartRef.current.setOption(option);

    const ro = new ResizeObserver(() => chartRef.current?.resize());
    ro.observe(container);

    return () => {
      ro.disconnect();
      if (chartRef.current) {
        chartRef.current.dispose();
        chartRef.current = null;
      }
    };
  }, [data, height]);

  // Empty-state: rendered by DeviceDetail before this component is mounted.
  // If we reach here with empty validData, the effect already returned early —
  // show a placeholder so the panel height is preserved.
  return (
    <div ref={containerRef} className="w-full" style={{ height }}>
      {/* ECharts renders directly onto this container element */}
    </div>
  );
};

export default CpuHeatmap;
