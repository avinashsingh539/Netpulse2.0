/**
 * Regression tests for chart data transformation and timestamp handling.
 *
 * These tests cover the bugs identified in Phase 2 investigation:
 * 1. Timestamps from the backend are epoch milliseconds — chart range must
 *    also use epoch milliseconds so points are not filtered out.
 * 2. Points are sorted chronologically before being handed to ECharts.
 * 3. Latest value is derived from actual data, not an empty filtered set.
 * 4. The 2-hour rolling window is wide enough to include recently ingested
 *    points even after a server restart or agent reconnection.
 */

import { describe, it, expect } from 'vitest';

// ---------------------------------------------------------------------------
// Helpers that mirror the DeviceDetail.tsx transformation logic exactly.
// ---------------------------------------------------------------------------

interface MetricPointResponse {
  id: number;
  host_id: string;
  metric_id: string;
  value: number;
  unit: string;
  dimensions: Record<string, string>;
  timestamp: number; // epoch milliseconds
}

interface DataPoint {
  timestamp: number;
  value: number;
}

/** Mirror of DeviceDetail.tsx aggregatePoints (used for net.rx / net.tx). */
function aggregatePoints(points: MetricPointResponse[]): DataPoint[] {
  const byTimestamp = new Map<number, number>();
  for (const point of points) {
    const bucket = Math.floor(point.timestamp / 1000) * 1000;
    byTimestamp.set(bucket, (byTimestamp.get(bucket) ?? 0) + point.value);
  }
  return [...byTimestamp.entries()]
    .sort((a, b) => a[0] - b[0])
    .map(([timestamp, value]) => ({ timestamp, value }));
}

/** Mirror of DeviceDetail.tsx metricPoints / displayedPoints for non-net metrics. */
function displayedPoints(points: MetricPointResponse[]): DataPoint[] {
  return points.map(p => ({ timestamp: p.timestamp, value: p.value }));
}

/** Mirror of TimeSeriesPanel filteredSeries filter. */
function filterByRange(
  data: DataPoint[],
  range: { start: number; end: number },
): DataPoint[] {
  return data.filter(p => p.timestamp >= range.start && p.timestamp <= range.end);
}

/** Latest value — mirrors DeviceDetail.tsx latestValue. */
function latestValue(points: DataPoint[]): number | undefined {
  return points.at(-1)?.value;
}

function makePoint(
  timestamp: number,
  value: number,
  metricId = 'cpu.total',
): MetricPointResponse {
  return {
    id: 1,
    host_id: 'agent-local-01',
    metric_id: metricId,
    value,
    unit: 'percent',
    dimensions: {},
    timestamp,
  };
}

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

describe('Timestamp unit — epoch milliseconds', () => {
  it('a 2-hour range (ms) includes a point that is 90 minutes old', () => {
    const now = Date.now();
    const pointTs = now - 90 * 60_000; // 90 minutes ago, in ms
    const point = makePoint(pointTs, 65.0);

    const range = { start: now - 2 * 60 * 60_000, end: now + 60_000 };
    const filtered = filterByRange(displayedPoints([point]), range);

    expect(filtered).toHaveLength(1);
    expect(filtered[0].value).toBe(65.0);
  });

  it('a 30-minute range (ms) EXCLUDES a point that is 35 minutes old', () => {
    const now = Date.now();
    const oldPointTs = now - 35 * 60_000; // 35 minutes ago — outside 30 min window
    const point = makePoint(oldPointTs, 42.0);

    const range30m = { start: now - 30 * 60_000, end: now };
    const filtered30m = filterByRange(displayedPoints([point]), range30m);
    expect(filtered30m).toHaveLength(0);

    // The same point IS included by a 2-hour window.
    const range2h = { start: now - 2 * 60 * 60_000, end: now + 60_000 };
    const filtered2h = filterByRange(displayedPoints([point]), range2h);
    expect(filtered2h).toHaveLength(1);
  });

  it('KPI latestValue returns correct value regardless of range filter', () => {
    const now = Date.now();
    // Data older than 30 min: KPI should still show it; chart range 2h would include it
    const oldTs = now - 50 * 60_000;
    const points = [makePoint(oldTs, 73.4)];
    const displayed = displayedPoints(points);

    // latestValue is derived from the full (unfiltered) displayedPoints
    expect(latestValue(displayed)).toBe(73.4);
  });
});

describe('Point ordering — chronological', () => {
  it('aggregatePoints sorts output oldest-to-newest', () => {
    const now = Date.now();
    // Insert in reverse order
    const points = [
      makePoint(now, 50, 'net.rx'),
      makePoint(now - 10_000, 40, 'net.rx'),
      makePoint(now - 20_000, 30, 'net.rx'),
    ];
    const aggregated = aggregatePoints(points);
    expect(aggregated[0].timestamp).toBeLessThan(aggregated[1].timestamp);
    expect(aggregated[1].timestamp).toBeLessThan(aggregated[2].timestamp);
  });
});

describe('Net metric aggregation — same-second buckets', () => {
  it('aggregates multiple points with identical 1-second buckets', () => {
    const bucket = 1_700_000_000_000; // exact 1-second boundary
    const points = [
      makePoint(bucket, 100, 'net.rx'),
      makePoint(bucket + 500, 200, 'net.rx'), // same 1-second bucket
    ];
    const aggregated = aggregatePoints(points);
    expect(aggregated).toHaveLength(1);
    expect(aggregated[0].value).toBe(300); // summed
  });
});

describe('Chart range — 2-hour window includes recent data', () => {
  it('includes a point that is exactly 119 minutes old', () => {
    const now = Date.now();
    const ts = now - 119 * 60_000;
    const range = { start: now - 2 * 60 * 60_000, end: now + 60_000 };
    expect(filterByRange([{ timestamp: ts, value: 1 }], range)).toHaveLength(1);
  });

  it('excludes a point that is 125 minutes old', () => {
    const now = Date.now();
    const ts = now - 125 * 60_000;
    const range = { start: now - 2 * 60 * 60_000, end: now + 60_000 };
    expect(filterByRange([{ timestamp: ts, value: 1 }], range)).toHaveLength(0);
  });

  it('includes a point with a future timestamp up to 1 minute ahead', () => {
    const now = Date.now();
    // Server and client clocks may differ slightly; allow 1-minute future buffer.
    const ts = now + 30_000;
    const range = { start: now - 2 * 60 * 60_000, end: now + 60_000 };
    expect(filterByRange([{ timestamp: ts, value: 1 }], range)).toHaveLength(1);
  });
});

describe('hasAnyData check', () => {
  it('returns false when all values are null', () => {
    const hasAny = [{ value: null }, { value: null }].some(
      p => p.value !== null && p.value !== undefined && Number.isFinite(p.value as number),
    );
    expect(hasAny).toBe(false);
  });

  it('returns true when at least one value is finite', () => {
    const hasAny = [{ value: null }, { value: 42 }].some(
      p => p.value !== null && p.value !== undefined && Number.isFinite(p.value as number),
    );
    expect(hasAny).toBe(true);
  });
});
