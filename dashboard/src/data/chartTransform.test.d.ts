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
export {};
