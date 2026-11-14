import React from 'react';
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
declare const CpuHeatmap: React.FC<CpuHeatmapProps>;
export default CpuHeatmap;
