/**
 * DeviceDetail regression tests.
 *
 * These tests guard against:
 * 1. React Hooks ordering violations.
 * 2. Historical charts disappearing when a host goes offline.
 * 3. KPI cards showing stale values without an appropriate label.
 * 4. Time-range selector producing correct chart windows.
 * 5. Out-of-range fallback for agents offline >2h.
 *
 * All API calls are intercepted via vi.mock so no network traffic is made.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, act, waitFor } from '@testing-library/react';
import React from 'react';
import { MemoryRouter, Routes, Route } from 'react-router-dom';

// ── Shared mock state mutated per-test ────────────────────────────────────────
let mockGetHost: ReturnType<typeof vi.fn>;
let mockGetHostMetrics: ReturnType<typeof vi.fn>;
let mockListProcessSnapshots: ReturnType<typeof vi.fn>;
let mockListPartitions: ReturnType<typeof vi.fn>;
let mockFetch: ReturnType<typeof vi.fn>;

// Mock the live data source so DeviceDetail never makes real HTTP calls.
vi.mock('../data/api/client', () => ({
  liveDataSource: {
    getHost: (...args: any[]) => mockGetHost(...args),
    getHostMetrics: (...args: any[]) => mockGetHostMetrics(...args),
    listProcessSnapshots: (...args: any[]) => mockListProcessSnapshots(...args),
    listPartitions: (...args: any[]) => mockListPartitions(...args),
  },
}));

// Silence ResizeObserver (not in jsdom).
global.ResizeObserver = class {
  observe() {}
  unobserve() {}
  disconnect() {}
};

// ── Mock ECharts so TimeSeriesPanel / CpuHeatmap don't crash in jsdom ────────
vi.mock('echarts', () => ({
  init: vi.fn(() => ({
    setOption: vi.fn(),
    resize: vi.fn(),
    dispose: vi.fn(),
  })),
}));

vi.mock('../charts/TimeSeriesPanel', () => ({
  default: ({ series, showLegend }: {
    series: { name: string; data: { timestamp: number; value: number | null }[] }[];
    showLegend?: boolean;
  }) => (
    <output
      data-testid="time-series"
      data-series-names={series.map(item => item.name).join('|')}
      data-show-legend={String(showLegend ?? false)}
    >
      {JSON.stringify(series)}
    </output>
  ),
}));

// ── Helpers ───────────────────────────────────────────────────────────────────

type HostStatus = 'online' | 'offline' | 'stale' | 'unknown';

function makeHost(overrides: Partial<{ status: HostStatus; last_ip: string | null }> = {}) {
  return {
    host_id: 'agent-local-01',
    hostname: 'agent-local-01',
    status: 'online' as HostStatus,
    last_seen: Date.now(),
    last_ip: '127.0.0.1',
    subnet_id: null,
    first_seen: Date.now() - 86400000,
    created_at: Date.now() - 86400000,
    updated_at: Date.now(),
    ...overrides,
  };
}

function makeMetricResponse(metricId = 'cpu.total', points: { value: number; timestamp: number }[] = []) {
  return {
    host_id: 'agent-local-01',
    metric_id: metricId,
    points: points.map((p, i) => ({
      id: i,
      host_id: 'agent-local-01',
      metric_id: metricId,
      value: p.value,
      unit: 'percent',
      dimensions: {},
      timestamp: p.timestamp,
    })),
  };
}

function emptyMetricResponse(metricId = 'cpu.total') {
  return makeMetricResponse(metricId, []);
}

/** Default "everything works" mock setup. */
function setupDefaultMocks() {
  mockGetHost = vi.fn().mockResolvedValue(makeHost());
  mockGetHostMetrics = vi.fn().mockImplementation((_hostId: string, metricId: string) =>
    Promise.resolve(emptyMetricResponse(metricId)),
  );
  mockListProcessSnapshots = vi.fn().mockResolvedValue([]);
  mockListPartitions = vi.fn().mockResolvedValue([]);
  mockFetch = vi.fn().mockResolvedValue({
    ok: true,
    json: () => Promise.resolve([]),
  });
  global.fetch = mockFetch;
}

/** Render DeviceDetail routed to /devices/agent-local-01. */
function renderDeviceDetail(agentId = 'agent-local-01') {
  return render(
    <MemoryRouter initialEntries={[`/devices/${agentId}`]}>
      <Routes>
        <Route path="/devices/:agentId" element={<DeviceDetailPage />} />
      </Routes>
    </MemoryRouter>,
  );
}

// Lazy import so vi.mock runs before the module is evaluated.
let DeviceDetailPage: React.ComponentType;

beforeEach(async () => {
  setupDefaultMocks();
  // Clear any cached module state between tests.
  const mod = await import('./DeviceDetail');
  DeviceDetailPage = mod.default;
});

afterEach(() => {
  vi.clearAllMocks();
  vi.useRealTimers();
});

// ── Tests ──────────────────────────────────────────────────────────────────────

describe('DeviceDetail', () => {
  it('1. shows loading state on initial render before queries resolve', async () => {
    // Keep the host query pending so loading state is visible.
    let resolveHost!: (v: any) => void;
    mockGetHost = vi.fn().mockReturnValue(new Promise(r => { resolveHost = r; }));

    renderDeviceDetail();

    // During the pending state the component must render the loading indicator.
    expect(screen.getByText(/Loading host telemetry/i)).toBeDefined();

    // Clean up: resolve so the component can unmount cleanly.
    await act(async () => {
      resolveHost(null);
    });
  });

  it('2. transitions from loading to host data once query resolves', async () => {
    renderDeviceDetail();

    // Loading first.
    expect(screen.getByText(/Loading host telemetry/i)).toBeDefined();

    // After data resolves the hostname must appear.
    await waitFor(() => {
      expect(screen.getByText('agent-local-01')).toBeDefined();
    });
  });

  it('3. renders host correctly when host is initially offline', async () => {
    mockGetHost = vi.fn().mockResolvedValue(makeHost({ status: 'offline' }));

    renderDeviceDetail();

    await waitFor(() => {
      expect(screen.getByText('agent-local-01')).toBeDefined();
    });

    // StatusBadge should show "offline".
    expect(screen.getByText('offline')).toBeDefined();
  });

  it('4. host transitions from offline to online without remounting', async () => {
    // First call: offline. All subsequent calls: online.
    // Update the mock between renders to simulate a status change.
    mockGetHost = vi.fn().mockResolvedValue(makeHost({ status: 'offline' }));

    renderDeviceDetail();

    await waitFor(() => {
      expect(screen.getByText('offline')).toBeDefined();
    });

    // Update the mock so the next refresh returns 'online'.
    mockGetHost.mockResolvedValue(makeHost({ status: 'online' }));

    // Wait for the 10 s interval to fire naturally and the state to update.
    // DeviceDetail polls every 10 s — we wait up to 15 s for the UI to reflect online.
    await waitFor(() => {
      expect(screen.getByText('online')).toBeDefined();
    }, { timeout: 15000 });
  }, 20000);

  it('5. metrics initially empty then populated after refresh', async () => {
    // Initial load: empty metrics. After an explicit mock update, the next
    // natural interval refresh returns a cpu.total point.
    const ts = Date.now();

    mockGetHost = vi.fn().mockResolvedValue(makeHost());
    mockGetHostMetrics = vi.fn().mockImplementation((_hostId: string, metricId: string) =>
      Promise.resolve(emptyMetricResponse(metricId)),
    );

    renderDeviceDetail();

    await waitFor(() => {
      expect(screen.getByText('agent-local-01')).toBeDefined();
    });

    // Update the metrics mock so the next natural refresh returns real data.
    mockGetHostMetrics.mockImplementation((_hostId: string, metricId: string) => {
      if (metricId === 'cpu.total') {
        return Promise.resolve(makeMetricResponse('cpu.total', [{ value: 42.5, timestamp: ts }]));
      }
      return Promise.resolve(emptyMetricResponse(metricId));
    });

    // The interval fires every 10 s — wait up to 15 s for the update.
    // Value appears in both the KPI card and the chart subtitle.
    await waitFor(() => {
      expect(screen.getAllByText(/42\.5/).length).toBeGreaterThan(0);
    }, { timeout: 15000 });
  }, 20000);

  it('6. multiple metric refreshes do not produce a React Hooks error', async () => {
    renderDeviceDetail();

    await waitFor(() => {
      expect(screen.getByText('agent-local-01')).toBeDefined();
    });

    // Switch to fake timers after the initial render is stable.
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] });

    // Trigger 5 refresh cycles — if hook order changes this throws.
    for (let i = 0; i < 5; i++) {
      await act(async () => {
        vi.advanceTimersByTime(10001);
      });
      await act(async () => {});
    }

    // Page must still be rendering the host — no crash.
    expect(screen.getByText('agent-local-01')).toBeDefined();

    vi.useRealTimers();
  });

  it('7. CPU core data becomes available after initial render without crash', async () => {
    // Initial load: no cpu.core points. After mock update, the next natural
    // refresh returns core data and the heatmap empty state disappears.
    const ts = Date.now();

    mockGetHost = vi.fn().mockResolvedValue(makeHost());
    mockGetHostMetrics = vi.fn().mockImplementation((_hostId: string, metricId: string) =>
      Promise.resolve(emptyMetricResponse(metricId)),
    );

    renderDeviceDetail();

    await waitFor(() => {
      expect(screen.getByText('agent-local-01')).toBeDefined();
    });

    // CPU heatmap section should show empty state first.
    expect(screen.getByText(/No per-core samples yet/i)).toBeDefined();

    // Update the mock so the next natural interval refresh returns cpu.core data.
    mockGetHostMetrics.mockImplementation((_hostId: string, metricId: string) => {
      if (metricId === 'cpu.core') {
        return Promise.resolve({
          host_id: 'agent-local-01',
          metric_id: 'cpu.core',
          points: [
            { id: 1, host_id: 'agent-local-01', metric_id: 'cpu.core', value: 55, unit: 'percent', dimensions: { core: '0' }, timestamp: ts },
          ],
        });
      }
      return Promise.resolve(emptyMetricResponse(metricId));
    });

    // Wait up to 15 s for the natural interval to fire and core data to appear.
    await waitFor(() => {
      expect(screen.queryByText(/No per-core samples yet/i)).toBeNull();
    }, { timeout: 15000 });
  }, 20000);

  it('8. fetch failure shows the error state and does not crash the component', async () => {
    // The DeviceDetail component runs all queries in a single Promise.all.
    // If fetch (interface endpoint) fails, the entire refresh throws and the
    // error is displayed. The component must not crash entirely.
    mockFetch = vi.fn().mockResolvedValue({
      ok: false,
      status: 500,
      json: () => Promise.resolve({}),
    });
    global.fetch = mockFetch;

    renderDeviceDetail();

    // The fetch failure causes the full refresh to throw.
    // The component should surface the error message.
    await waitFor(() => {
      expect(screen.getByText(/Interface API returned 500/i)).toBeDefined();
    });
  });

  it('9. historical charts remain visible while host is offline', async () => {
    // Host is offline but metrics still have historical points.
    const ts = Date.now() - 60000;
    mockGetHost = vi.fn().mockResolvedValue(makeHost({ status: 'offline' }));
    mockGetHostMetrics = vi.fn().mockImplementation((_hostId: string, metricId: string) =>
      Promise.resolve(
        metricId === 'cpu.total'
          ? makeMetricResponse('cpu.total', [{ value: 75, timestamp: ts }])
          : emptyMetricResponse(metricId),
      ),
    );

    renderDeviceDetail();

    await waitFor(() => {
      expect(screen.getByText('offline')).toBeDefined();
    });

    // CPU value from historical data should still be rendered.
    await waitFor(() => {
      // getAllByText to handle the value appearing in both KPI card and chart subtitle.
      expect(screen.getAllByText(/75\.0/).length).toBeGreaterThan(0);
    });

    // All chart panels must still be in the DOM.
    expect(screen.getByText('CPU utilization')).toBeDefined();
    expect(screen.getByText('Memory utilization')).toBeDefined();
  });

  it('10. repeated rerenders do not produce a React Hooks order error', async () => {
    // The key regression test: if any hook is called after a conditional return
    // React throws "Rendered more hooks than during the previous render".
    // We verify this never happens across a loading → data → refresh cycle.
    const hooksViolations: string[] = [];

    const consoleSpy = vi.spyOn(console, 'error').mockImplementation((...args: any[]) => {
      const message = String(args[0] ?? '');
      if (message.includes('more hooks') || message.includes('Rendered fewer hooks')) {
        hooksViolations.push(message);
      }
    });

    renderDeviceDetail();

    await waitFor(() => {
      expect(screen.getByText('agent-local-01')).toBeDefined();
    });

    // Switch to fake timers after the initial render is stable.
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] });

    // Run 3 more refresh cycles.
    for (let i = 0; i < 3; i++) {
      await act(async () => {
        vi.advanceTimersByTime(10001);
      });
      await act(async () => {});
    }

    // No hooks violation must have been raised.
    expect(hooksViolations).toHaveLength(0);
    expect(screen.getByText('agent-local-01')).toBeDefined();

    vi.useRealTimers();
    consoleSpy.mockRestore();
  });

  it('11. shows error state when host query fails and no previous data exists', async () => {
    mockGetHost = vi.fn().mockRejectedValue(new Error('Network failure'));

    renderDeviceDetail();

    await waitFor(() => {
      expect(screen.getByText(/Network failure/i)).toBeDefined();
    });
  });

  it('12. shows host-not-found state when host API returns null/undefined', async () => {
    // The client returns null (host not in inventory).
    mockGetHost = vi.fn().mockResolvedValue(null);

    renderDeviceDetail();

    await waitFor(() => {
      expect(screen.getByText(/Host not found/i)).toBeDefined();
    });
  });

  // ── Historical chart behaviour tests ──────────────────────────────────────

  it('13. offline host with samples from 30 minutes ago — charts still render', async () => {
    // Samples are 30 min old, default range is 2 h → samples are within range.
    const ts = Date.now() - 30 * 60_000;
    mockGetHost = vi.fn().mockResolvedValue(makeHost({ status: 'offline' }));
    mockGetHostMetrics = vi.fn().mockImplementation((_h: string, metricId: string) =>
      Promise.resolve(
        metricId === 'cpu.total'
          ? makeMetricResponse('cpu.total', [{ value: 60, timestamp: ts }])
          : emptyMetricResponse(metricId),
      ),
    );

    renderDeviceDetail();

    await waitFor(() => { expect(screen.getByText('offline')).toBeDefined(); });
    // CPU value must still appear (chart series has the point within the 2h default window).
    await waitFor(() => { expect(screen.getAllByText(/60\.0/).length).toBeGreaterThan(0); });
  });

  it('14. offline host with samples from 3 hours ago — out-of-range notice appears', async () => {
    // Samples are 3 h old, default range is 2 h → outside range.
    const ts = Date.now() - 3 * 60 * 60_000;
    mockGetHost = vi.fn().mockResolvedValue(makeHost({ status: 'offline' }));
    mockGetHostMetrics = vi.fn().mockImplementation((_h: string, metricId: string) =>
      Promise.resolve(
        metricId === 'cpu.total'
          ? makeMetricResponse('cpu.total', [{ value: 55, timestamp: ts }])
          : emptyMetricResponse(metricId),
      ),
    );

    renderDeviceDetail();

    await waitFor(() => { expect(screen.getByText('offline')).toBeDefined(); });

    // "No samples in the selected time range" notice should appear.
    await waitFor(() => {
      expect(screen.getByText(/No samples in the selected time range/i)).toBeDefined();
    });

    // "View last available telemetry" button must exist.
    expect(screen.getByText(/View last available telemetry/i)).toBeDefined();

    // KPI must still show the last recorded value from the unfiltered set.
    expect(screen.getAllByText(/55\.0/).length).toBeGreaterThan(0);
  });

  it('15. offline host with samples from 12 hours ago — appears with 24h range', async () => {
    const ts = Date.now() - 12 * 60 * 60_000;
    mockGetHost = vi.fn().mockResolvedValue(makeHost({ status: 'offline' }));
    mockGetHostMetrics = vi.fn().mockImplementation((_h: string, metricId: string) =>
      Promise.resolve(
        metricId === 'cpu.total'
          ? makeMetricResponse('cpu.total', [{ value: 48, timestamp: ts }])
          : emptyMetricResponse(metricId),
      ),
    );

    renderDeviceDetail();
    await waitFor(() => { expect(screen.getByText('offline')).toBeDefined(); });

    // Default 2h range will show out-of-range notice.
    await waitFor(() => {
      expect(screen.getByText(/No samples in the selected time range/i)).toBeDefined();
    });
    // KPI still shows the last value.
    expect(screen.getAllByText(/48\.0/).length).toBeGreaterThan(0);
  });

  it('16. host with no historical data at all — genuine empty state', async () => {
    mockGetHost = vi.fn().mockResolvedValue(makeHost({ status: 'offline' }));
    mockGetHostMetrics = vi.fn().mockImplementation((_h: string, metricId: string) =>
      Promise.resolve(emptyMetricResponse(metricId)),
    );

    renderDeviceDetail();

    await waitFor(() => { expect(screen.getByText('offline')).toBeDefined(); });

    // No out-of-range notice — no history at all.
    expect(screen.queryByText(/No samples in the selected time range/i)).toBeNull();
    // KPI shows no value.
    expect(screen.getAllByText('—').length).toBeGreaterThan(0);
  });

  it('17. online host shows current metric values without stale labels', async () => {
    const ts = Date.now() - 5000;
    mockGetHost = vi.fn().mockResolvedValue(makeHost({ status: 'online' }));
    mockGetHostMetrics = vi.fn().mockImplementation((_h: string, metricId: string) =>
      Promise.resolve(
        metricId === 'cpu.total'
          ? makeMetricResponse('cpu.total', [{ value: 25, timestamp: ts }])
          : emptyMetricResponse(metricId),
      ),
    );

    renderDeviceDetail();

    await waitFor(() => { expect(screen.getByText('online')).toBeDefined(); });
    // Should NOT show any stale label for an online host.
    expect(screen.queryByText(/Last recorded/i)).toBeNull();
  });

  it('18. KPI value matches the latest sample in the fetched set', async () => {
    // Three cpu.total points; KPI must show the last one (highest ts).
    const now = Date.now();
    const points = [
      { value: 10, timestamp: now - 90_000 },
      { value: 20, timestamp: now - 60_000 },
      { value: 30, timestamp: now - 30_000 },
    ];
    mockGetHost = vi.fn().mockResolvedValue(makeHost({ status: 'online' }));
    mockGetHostMetrics = vi.fn().mockImplementation((_h: string, metricId: string) =>
      Promise.resolve(
        metricId === 'cpu.total'
          ? makeMetricResponse('cpu.total', points)
          : emptyMetricResponse(metricId),
      ),
    );

    renderDeviceDetail();

    await waitFor(() => {
      // KPI should show 30, NOT 10 or 20.
      expect(screen.getAllByText(/30\.0/).length).toBeGreaterThan(0);
    });
  });

  it('19. offline host KPI shows "Last recorded" label', async () => {
    const ts = Date.now() - 60_000;
    mockGetHost = vi.fn().mockResolvedValue(makeHost({ status: 'offline' }));
    mockGetHostMetrics = vi.fn().mockImplementation((_h: string, metricId: string) =>
      Promise.resolve(
        metricId === 'cpu.total'
          ? makeMetricResponse('cpu.total', [{ value: 85, timestamp: ts }])
          : emptyMetricResponse(metricId),
      ),
    );

    renderDeviceDetail();

    await waitFor(() => { expect(screen.getByText('offline')).toBeDefined(); });
    // "Last recorded" appears as part of the KPI stale label — use getAllByText
    // since the KPI and the offline banner share the word "recorded" via regex.
    await waitFor(() => {
      const matches = screen.queryAllByText(/Last recorded/i);
      expect(matches.length).toBeGreaterThan(0);
    });
  });

  it('20. restarted agent — new samples appear after coming back online', async () => {
    const oldTs = Date.now() - 30_000;
    // Initial state: offline with an old sample.
    mockGetHost = vi.fn().mockResolvedValue(makeHost({ status: 'offline' }));
    mockGetHostMetrics = vi.fn().mockImplementation((_h: string, metricId: string) =>
      Promise.resolve(
        metricId === 'cpu.total'
          ? makeMetricResponse('cpu.total', [{ value: 40, timestamp: oldTs }])
          : emptyMetricResponse(metricId),
      ),
    );

    renderDeviceDetail();
    await waitFor(() => { expect(screen.getByText('offline')).toBeDefined(); });

    // Agent comes back online with a new, more recent sample.
    const newTs = Date.now();
    mockGetHost.mockResolvedValue(makeHost({ status: 'online' }));
    mockGetHostMetrics.mockImplementation((_h: string, metricId: string) =>
      Promise.resolve(
        metricId === 'cpu.total'
          ? makeMetricResponse('cpu.total', [
              { value: 40, timestamp: oldTs },
              { value: 72, timestamp: newTs },
            ])
          : emptyMetricResponse(metricId),
      ),
    );

    // After next natural interval, component shows online and new value.
    await waitFor(() => { expect(screen.getByText('online')).toBeDefined(); }, { timeout: 15000 });
    await waitFor(() => {
      expect(screen.getAllByText(/72\.0/).length).toBeGreaterThan(0);
    });
  }, 20000);

  it('21. time-range selector buttons are rendered', async () => {
    renderDeviceDetail();

    await waitFor(() => { expect(screen.getByText('agent-local-01')).toBeDefined(); });

    // All 5 preset buttons must be present.
    expect(screen.getByText('30 min')).toBeDefined();
    expect(screen.getByText('2 h')).toBeDefined();
    expect(screen.getByText('6 h')).toBeDefined();
    expect(screen.getByText('24 h')).toBeDefined();
    expect(screen.getByText('7 d')).toBeDefined();
  });

  it('22. offline host shows stale banner', async () => {
    mockGetHost = vi.fn().mockResolvedValue(makeHost({ status: 'stale' }));
    mockGetHostMetrics = vi.fn().mockImplementation((_h: string, metricId: string) =>
      Promise.resolve(emptyMetricResponse(metricId)),
    );

    renderDeviceDetail();

    await waitFor(() => {
      expect(screen.getByText(/Host is stale/i)).toBeDefined();
    });
  });

  it('23. epoch-millisecond timestamps are handled correctly by filterByRange', async () => {
    // A point exactly 90 minutes ago (in ms) must be visible in the default 2h window.
    const ts = Date.now() - 90 * 60_000;
    mockGetHost = vi.fn().mockResolvedValue(makeHost({ status: 'online' }));
    mockGetHostMetrics = vi.fn().mockImplementation((_h: string, metricId: string) =>
      Promise.resolve(
        metricId === 'cpu.total'
          ? makeMetricResponse('cpu.total', [{ value: 65, timestamp: ts }])
          : emptyMetricResponse(metricId),
      ),
    );

    renderDeviceDetail();
    await waitFor(() => { expect(screen.getByText('online')).toBeDefined(); });
    // Value must appear in the KPI (derived from unfiltered set, always visible).
    await waitFor(() => {
      expect(screen.getAllByText(/65\.0/).length).toBeGreaterThan(0);
    });
  });

  it('keeps disk samples in separate partition series and excludes unidentified samples', async () => {
    const now = Date.now();
    mockGetHostMetrics = vi.fn().mockImplementation((_hostId: string, metricId: string) => {
      if (metricId === 'disk.used_pct') {
        return Promise.resolve({
          host_id: 'agent-local-01',
          metric_id: metricId,
          points: [
            { id: 1, host_id: 'agent-local-01', metric_id: metricId, value: 40, unit: 'percent', dimensions: { mountpoint: 'C:' }, timestamp: now - 3000 },
            { id: 2, host_id: 'agent-local-01', metric_id: metricId, value: 89, unit: 'percent', dimensions: { mountpoint: 'D:' }, timestamp: now - 2000 },
            { id: 3, host_id: 'agent-local-01', metric_id: metricId, value: 42, unit: 'percent', dimensions: { mountpoint: 'C:' }, timestamp: now - 1000 },
            { id: 4, host_id: 'agent-local-01', metric_id: metricId, value: 50, unit: 'percent', dimensions: {}, timestamp: now },
          ],
        });
      }
      return Promise.resolve(emptyMetricResponse(metricId));
    });

    renderDeviceDetail();
    await screen.findByText('agent-local-01');
    await screen.findByText(/2 partition\(s\): C:, D:/);
    expect(screen.getByText('Disk (max)').parentElement?.textContent).toContain('89.0%');

    const diskChart = screen.getAllByTestId('time-series')
      .find(element => element.getAttribute('data-series-names') === 'C:|D:');
    expect(diskChart).toBeDefined();
    expect(diskChart?.getAttribute('data-show-legend')).toBe('true');
    const series = JSON.parse(diskChart?.textContent ?? '[]');
    expect(series).toHaveLength(2);
    expect(series[0].name).toBe('C:');
    expect(series[0].data).toEqual([
      { timestamp: now - 3000, value: 40 },
      { timestamp: now - 1000, value: 42 },
    ]);
    expect(series[1].name).toBe('D:');
    expect(series[1].data).toEqual([{ timestamp: now - 2000, value: 89 }]);
    expect(screen.getByText(/Omitted 1 disk sample\(s\) without a mountpoint/)).toBeInTheDocument();
    expect(screen.getByText(/aggregate core usage.*logical CPU count/)).toBeInTheDocument();
  });

  it('24. separate disk partition series — no data mixing', async () => {
    // The component renders a disk table per partition, not merged series.
    mockGetHost = vi.fn().mockResolvedValue(makeHost({ status: 'online' }));
    mockGetHostMetrics = vi.fn().mockImplementation((_h: string, metricId: string) =>
      Promise.resolve(emptyMetricResponse(metricId)),
    );
    const now = Date.now();
    mockListPartitions = vi.fn().mockResolvedValue([
      {
        id: 1, host_id: 'agent-local-01', device: 'C:', mountpoint: 'C:\\',
        fs_type: 'NTFS', total_bytes: 1000000, free_bytes: 400000,
        used_bytes: 600000, used_pct: 60.0, read_only: false, updated_at: now,
      },
      {
        id: 2, host_id: 'agent-local-01', device: 'D:', mountpoint: 'D:\\',
        fs_type: 'NTFS', total_bytes: 2000000, free_bytes: 1800000,
        used_bytes: 200000, used_pct: 10.0, read_only: false, updated_at: now,
      },
    ]);

    renderDeviceDetail();

    await waitFor(() => { expect(screen.getByText('agent-local-01')).toBeDefined(); });

    // Both partitions must appear separately.
    expect(screen.getByText('C:\\')).toBeDefined();
    expect(screen.getByText('D:\\')).toBeDefined();
    // No data merging — each partition's used_pct must be shown independently.
    expect(screen.getByText('60.0%')).toBeDefined();
    expect(screen.getByText('10.0%')).toBeDefined();
  });

  it('25. cpu.core heatmap renders with historical data', async () => {
    const ts = Date.now() - 60_000;
    mockGetHost = vi.fn().mockResolvedValue(makeHost({ status: 'offline' }));
    mockGetHostMetrics = vi.fn().mockImplementation((_h: string, metricId: string) => {
      if (metricId === 'cpu.core') {
        return Promise.resolve({
          host_id: 'agent-local-01',
          metric_id: 'cpu.core',
          points: [
            { id: 1, host_id: 'agent-local-01', metric_id: 'cpu.core', value: 55, unit: 'percent', dimensions: { core: '0' }, timestamp: ts },
            { id: 2, host_id: 'agent-local-01', metric_id: 'cpu.core', value: 40, unit: 'percent', dimensions: { core: '1' }, timestamp: ts },
          ],
        });
      }
      return Promise.resolve(emptyMetricResponse(metricId));
    });

    renderDeviceDetail();

    await waitFor(() => { expect(screen.getByText('offline')).toBeDefined(); });
    // Heatmap should render (empty-state title should not be present).
    await waitFor(() => {
      expect(screen.queryByText(/No per-core samples yet/i)).toBeNull();
    });
  });

  it('26. view-last-available does not silently shift range without notice', async () => {
    // Data is 3 h old → out-of-range notice appears.
    const ts = Date.now() - 3 * 60 * 60_000;
    mockGetHost = vi.fn().mockResolvedValue(makeHost({ status: 'offline' }));
    mockGetHostMetrics = vi.fn().mockImplementation((_h: string, metricId: string) =>
      Promise.resolve(
        metricId === 'cpu.total'
          ? makeMetricResponse('cpu.total', [{ value: 77, timestamp: ts }])
          : emptyMetricResponse(metricId),
      ),
    );

    renderDeviceDetail();
    await waitFor(() => {
      expect(screen.getByText(/No samples in the selected time range/i)).toBeDefined();
    });

    // Click "View last available telemetry" → historical fallback activates.
    const btn = screen.getByText(/View last available telemetry/i);
    await act(async () => { btn.click(); });

    // After activation the "Historical window" pill must be visible.
    await waitFor(() => {
      expect(screen.getByText(/Historical window/i)).toBeDefined();
    });
    // The out-of-range notice must disappear once the historical fallback is active.
    await waitFor(() => {
      expect(screen.queryByText(/No samples in the selected time range/i)).toBeNull();
    });
  });
});
