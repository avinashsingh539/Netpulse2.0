// Metric definitions, units, and formatting helpers for NetPulse 2.0.
// These must match the backend VALID_METRIC_IDS exactly.

import type { MetricId, MetricUnit } from './types';
import { METRIC_IDS, METRIC_UNITS } from './types';
import { fmtPercent, fmtRate, fmtMs } from './format';

// Human-readable display names for each metric
export const METRIC_DISPLAY_NAMES: Record<MetricId, string> = {
  [METRIC_IDS.CPU_TOTAL]: 'CPU Total',
  [METRIC_IDS.MEM_USED_PCT]: 'Memory Used',
  [METRIC_IDS.DISK_USED_PCT]: 'Disk Used',
  [METRIC_IDS.NET_RX]: 'Network RX',
  [METRIC_IDS.NET_TX]: 'Network TX',
  [METRIC_IDS.NET_INTERFACE_UP]: 'Interface Status',
  [METRIC_IDS.PROBE_LATENCY]: 'Probe Latency',
  [METRIC_IDS.PROBE_LOSS]: 'Probe Packet Loss',
  [METRIC_IDS.PROBE_JITTER]: 'Probe Jitter',
};

// Short display names for compact UIs
export const METRIC_SHORT_NAMES: Record<MetricId, string> = {
  [METRIC_IDS.CPU_TOTAL]: 'CPU',
  [METRIC_IDS.MEM_USED_PCT]: 'Mem',
  [METRIC_IDS.DISK_USED_PCT]: 'Disk',
  [METRIC_IDS.NET_RX]: 'RX',
  [METRIC_IDS.NET_TX]: 'TX',
  [METRIC_IDS.NET_INTERFACE_UP]: 'Link',
  [METRIC_IDS.PROBE_LATENCY]: 'Latency',
  [METRIC_IDS.PROBE_LOSS]: 'Loss',
  [METRIC_IDS.PROBE_JITTER]: 'Jitter',
};

// Unit label for display
export const UNIT_LABELS: Record<MetricUnit, string> = {
  percent: '%',
  milliseconds: 'ms',
  bytes_per_second: 'B/s',
  boolean: 'status',
};

// Color for each metric (consistent across charts, cards, tables)
export const METRIC_COLORS: Record<MetricId, string> = {
  [METRIC_IDS.CPU_TOTAL]: '#5B8DEF',
  [METRIC_IDS.MEM_USED_PCT]: '#A78BFA',
  [METRIC_IDS.DISK_USED_PCT]: '#F5A524',
  [METRIC_IDS.NET_RX]: '#38BDF8',
  [METRIC_IDS.NET_TX]: '#2DD4BF',
  [METRIC_IDS.NET_INTERFACE_UP]: '#22C55E',
  [METRIC_IDS.PROBE_LATENCY]: '#EC4899',
  [METRIC_IDS.PROBE_LOSS]: '#FBBF24',
  [METRIC_IDS.PROBE_JITTER]: '#2DD4BF',
};

// All valid metric IDs in a stable order
export const ALL_METRIC_IDS: MetricId[] = Object.values(METRIC_IDS);

// Check if a metric ID is valid
export function isValidMetricId(id: string): id is MetricId {
  return id in METRIC_UNITS;
}

// Get the unit for a metric ID
export function getMetricUnit(metricId: MetricId): MetricUnit {
  return METRIC_UNITS[metricId];
}

// Get the display name for a metric ID
export function getMetricDisplayName(metricId: MetricId): string {
  return METRIC_DISPLAY_NAMES[metricId];
}

// Get the short display name for a metric ID
export function getMetricShortName(metricId: MetricId): string {
  return METRIC_SHORT_NAMES[metricId];
}

// Format a metric value with its unit using centralized formatters
export function formatMetricValue(value: number | null | undefined, unit: MetricUnit): string {
  if (value === null || value === undefined) return '\u2014';
  switch (unit) {
    case 'percent':
      return fmtPercent(value);
    case 'milliseconds':
      return fmtMs(value);
    case 'bytes_per_second':
      return fmtRate(value);
    default:
      return String(value);
  }
}

// Format bytes per second with appropriate scale
export function formatBytesPerSecond(bps: number): string {
  return fmtRate(bps);
}