// Time range utilities for NetPulse 2.0.
// All timestamps are UTC epoch milliseconds.

export interface TimeRange {
  start: number;
  end: number;
  label: string;
}

// Common preset time ranges
export const TIME_RANGE_PRESETS: TimeRange[] = [
  { start: Date.now() - 5 * 60 * 1000, end: Date.now(), label: 'Last 5 minutes' },
  { start: Date.now() - 15 * 60 * 1000, end: Date.now(), label: 'Last 15 minutes' },
  { start: Date.now() - 60 * 60 * 1000, end: Date.now(), label: 'Last hour' },
  { start: Date.now() - 6 * 60 * 60 * 1000, end: Date.now(), label: 'Last 6 hours' },
  { start: Date.now() - 24 * 60 * 60 * 1000, end: Date.now(), label: 'Last 24 hours' },
  { start: Date.now() - 7 * 24 * 60 * 60 * 1000, end: Date.now(), label: 'Last 7 days' },
];

// Get the default time range (last hour)
export function getDefaultTimeRange(): TimeRange {
  return TIME_RANGE_PRESETS[2]; // Last hour
}

// Create a custom time range
export function createTimeRange(startMs: number, endMs: number, label: string): TimeRange {
  return { start: startMs, end: endMs, label };
}

// Check if a timestamp falls within a time range
export function isWithinRange(timestamp: number, range: TimeRange): boolean {
  return timestamp >= range.start && timestamp <= range.end;
}

// Filter metric points by time range
export function filterPointsByRange<T extends { timestamp: number }>(
  points: T[],
  range: TimeRange
): T[] {
  return points.filter((p) => isWithinRange(p.timestamp, range));
}

// Get the time range span in minutes
export function getRangeMinutes(range: TimeRange): number {
  return (range.end - range.start) / (1000 * 60);
}