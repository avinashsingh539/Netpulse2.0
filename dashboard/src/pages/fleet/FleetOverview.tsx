import React, { useState, useEffect } from 'react';
import { useFleetSummary, useHosts, useSubnets } from '../../data/api/hooks';
import { deriveFleetHealth, healthScoreColor } from '../../data/health';
import TimeSeriesPanel from '../../charts/TimeSeriesPanel';
import KPICard from '../../components/ui/KPICard';
import { StatusPill } from '../../components/ui/StatusPill';
import { HealthRing } from '../../components/ui/HealthRing';
import { ErrorState, LoadingState } from '../../components/ui/states';
import type { MetricId } from '../../data/types';
import { METRIC_COLORS, METRIC_DISPLAY_NAMES } from '../../data/metrics';
import { METRIC_IDS } from '../../data/types';
import { formatTime } from '../../data/format';

const KEY_METRICS: MetricId[] = [
  METRIC_IDS.CPU_TOTAL,
  METRIC_IDS.MEM_USED_PCT,
  METRIC_IDS.DISK_USED_PCT,
  METRIC_IDS.NET_RX,
  METRIC_IDS.NET_TX,
  METRIC_IDS.PROBE_LATENCY,
];

export const FleetOverview: React.FC = () => {
  const { isLoading: fleetLoading, error: fleetError } = useFleetSummary();
  const { data: hosts, isLoading: hostsLoading } = useHosts();
  const { data: subnets, isLoading: subnetsLoading } = useSubnets();

  const [lastUpdate, setLastUpdate] = useState<Date | null>(null);
  const [hostMetrics, setHostMetrics] = useState<Map<string, Record<string, number>>>(new Map());
  const hostList = hosts || [];

  useEffect(() => {
    if (!fleetLoading && !hostsLoading && !subnetsLoading) {
      setLastUpdate(new Date());
    }
  }, [fleetLoading, hostsLoading, subnetsLoading]);

  useEffect(() => {
    if (!hostList) return;
    let mounted = true;
    const metricsMap = new Map<string, Record<string, number>>();
    async function loadMetrics() {
      for (const host of hostList) {
        const latest: Record<string, number> = {};
        for (const metricId of KEY_METRICS) {
          try {
            const res = await fetch(`/api/v2/hosts/${host.host_id}/metrics?metric_id=${metricId}&limit=1`);
            if (res.ok) {
              const data = await res.json();
              const points = data.points || [];
              if (points.length > 0) {
                latest[metricId] = points[points.length - 1].value;
              }
            }
          } catch {
            // Skip failed metric fetches
          }
        }
        metricsMap.set(host.host_id, latest);
      }
      if (mounted) setHostMetrics(metricsMap);
    }
    loadMetrics();
    return () => { mounted = false; };
  }, [hostList]);

  const isLoading = fleetLoading || hostsLoading || subnetsLoading;

  if (isLoading) {
    return <LoadingState label="Loading fleet data..." />;
  }

  if (fleetError) {
    return <ErrorState title="Failed to load fleet data" onRetry={() => window.location.reload()} />;
  }
  const fleetHealth = deriveFleetHealth(hostList);

  const now = Date.now();
  const from = now - 300000;

  const buildSeries = (metricId: MetricId) => {
    const points = hostList.map((h) => {
      const m = hostMetrics.get(h.host_id);
      const latest = m?.[metricId];
      return latest !== null && latest !== undefined
        ? [{ timestamp: now, value: latest }]
        : [];
    }).flat();
    return {
      name: METRIC_DISPLAY_NAMES[metricId],
      data: points,
      color: METRIC_COLORS[metricId],
    };
  };

  const cpuSeries = buildSeries(METRIC_IDS.CPU_TOTAL);
  const memSeries = buildSeries(METRIC_IDS.MEM_USED_PCT);
  const diskSeries = buildSeries(METRIC_IDS.DISK_USED_PCT);
  const rxSeries = buildSeries(METRIC_IDS.NET_RX);
  const txSeries = buildSeries(METRIC_IDS.NET_TX);
  const latencySeries = buildSeries(METRIC_IDS.PROBE_LATENCY);
  const lossSeries = buildSeries(METRIC_IDS.PROBE_LOSS);

  const cpuThresholds = [
    { value: 80, label: 'Warn', color: '#F5A524' },
    { value: 95, label: 'Crit', color: '#F0524F' },
  ];

  const tableData = hostList.map((h: any) => ({
    hostname: h.hostname,
    ipAddress: h.last_ip || 'â€”',
    subnetId: h.subnet_id || 'â€”',
    status: h.status || 'unknown',
    cpu: (h as any).cpu ?? 0,
    mem: (h as any).mem ?? 0,
    disk: (h as any).disk ?? 0,
    latency: (h as any).latency ?? 0,
    lastSeen: h.last_seen ?? now,
  }));
  return (
    <div className="space-y-6">
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-[#E6EAF0]">Fleet Overview</h1>
          <p className="text-[#9AA6B8] text-sm">
            Real-time infrastructure health across {subnets?.length || 0} subnets, {hostList.length} hosts
          </p>
          <p className="text-[10px] text-[#6B7789] mt-1">
            Last updated: {lastUpdate ? formatTime(lastUpdate.getTime()) : 'â€”'}
          </p>
        </div>
        <div className="flex items-center gap-3">
          <span className="px-2 py-1 rounded text-[10px] bg-[#2FBF71]/20 text-[#2FBF71] border border-[#2FBF71]/30">
            Live data
          </span>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-6 gap-4">
        <KPICard value={{ label: 'Total Hosts', value: fleetHealth.total.toString(), color: '#5B8DEF' }} />
        <KPICard value={{ label: 'Online Hosts', value: fleetHealth.online.toString(), color: '#2FBF71' }} />
        <KPICard value={{ label: 'Warning Hosts', value: fleetHealth.stale.toString(), color: '#F5A524' }} />
        <KPICard value={{ label: 'Critical Hosts', value: fleetHealth.offline.toString(), color: '#F0524F' }} />
        <KPICard value={{ label: 'Offline Hosts', value: fleetHealth.unknown.toString(), color: '#6B7789' }} />
        <KPICard value={{ label: 'Fleet Health', value: (fleetHealth.healthScore ?? 0).toString(), unit: '/100', color: healthScoreColor(fleetHealth.healthScore ?? 0) }} />
      </div>
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="panel bg-[#111720] border border-[#232C3A] rounded-lg p-4">
          <h3 className="text-sm font-medium text-[#E6EAF0] mb-4">Fleet Health Distribution</h3>
          <div className="flex items-center justify-between">
            <div className="text-center">
              <HealthRing score={fleetHealth.healthScore ?? 0} size={80} />
              <div className="mt-2">
                <div className="text-2xl font-mono font-bold text-[#E6EAF0]">{fleetHealth.healthScore ?? 0}</div>
                <div className="text-[10px] text-[#9AA6B8]">Health Score</div>
              </div>
            </div>
            <div className="space-y-2">
              <div className="flex items-center gap-2">
                <span className="w-3 h-3 rounded-full bg-[#2FBF71]" />
                <span className="text-xs text-[#E6EAF0]">Healthy</span>
                <span className="text-xs font-mono text-[#2FBF71] ml-auto">{fleetHealth.online}</span>
              </div>
              <div className="flex items-center gap-2">
                <span className="w-3 h-3 rounded-full bg-[#F5A524]" />
                <span className="text-xs text-[#E6EAF0]">Warning</span>
                <span className="text-xs font-mono text-[#F5A524] ml-auto">{fleetHealth.stale}</span>
              </div>
              <div className="flex items-center gap-2">
                <span className="w-3 h-3 rounded-full bg-[#F0524F]" />
                <span className="text-xs text-[#E6EAF0]">Critical</span>
                <span className="text-xs font-mono text-[#F0524F] ml-auto">{fleetHealth.offline}</span>
              </div>
              <div className="flex items-center gap-2">
                <span className="w-3 h-3 rounded-full bg-[#6B7789]" />
                <span className="text-xs text-[#E6EAF0]">Offline</span>
                <span className="text-xs font-mono text-[#6B7789] ml-auto">{fleetHealth.unknown}</span>
              </div>
            </div>
          </div>
        </div>

        <TimeSeriesPanel series={[cpuSeries]} height={220} thresholds={cpuThresholds} range={{ start: from, end: now }} />
        <TimeSeriesPanel series={[memSeries]} height={220} thresholds={cpuThresholds} range={{ start: from, end: now }} />
      </div>
      <div className="grid grid-cols-1 lg:grid-cols-4 gap-4">
        <TimeSeriesPanel series={[diskSeries]} height={220} thresholds={cpuThresholds} range={{ start: from, end: now }} />
        <TimeSeriesPanel series={[rxSeries, txSeries]} height={220} range={{ start: from, end: now }} />
        <TimeSeriesPanel series={[latencySeries]} height={220} thresholds={[{ value: 50, label: 'Warn', color: '#F5A524' }, { value: 150, label: 'Crit', color: '#F0524F' }]} range={{ start: from, end: now }} />
        <TimeSeriesPanel series={[lossSeries]} height={220} thresholds={[{ value: 2, label: 'Warn', color: '#F5A524' }, { value: 10, label: 'Crit', color: '#F0524F' }]} range={{ start: from, end: now }} />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="panel bg-[#111720] border border-[#232C3A] rounded-lg p-4">
          <div className="flex items-center justify-between mb-4">
            <h3 className="text-sm font-medium text-[#E6EAF0]">Subnet Summary</h3>
            <span className="text-xs text-[#9AA6B8]">Click to drill down</span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-[#232C3A]">
                  <th className="px-3 py-2 text-left text-[#9AA6B8] uppercase">Subnet</th>
                  <th className="px-3 py-2 text-left text-[#9AA6B8] uppercase">CIDR</th>
                  <th className="px-3 py-2 text-right text-[#9AA6B8] uppercase">Hosts</th>
                  <th className="px-3 py-2 text-right text-[#9AA6B8] uppercase">Health</th>
                </tr>
              </thead>
              <tbody>
                {subnets?.map((subnet: any) => (
                  <tr key={subnet.id} className="border-b border-[#161D28] hover:bg-[#1B2433] cursor-pointer transition-colors">
                    <td className="px-3 py-2 text-[#E6EAF0]">{subnet.name}</td>
                    <td className="px-3 py-2 text-[#E6EAF0] font-mono">{subnet.cidr}</td>
                    <td className="px-3 py-2 text-right text-[#E6EAF0]">0</td>
                    <td className="px-3 py-2 text-right"><HealthRing score={0} size={24} /><span className="ml-1 text-xs font-mono">0</span></td>
                  </tr>
                )) || []}
              </tbody>
            </table>
          </div>
        </div>

        <div className="panel bg-[#111720] border border-[#232C3A] rounded-lg p-4">
          <div className="flex items-center justify-between mb-4">
            <h3 className="text-sm font-medium text-[#E6EAF0]">Host Inventory</h3>
            <span className="text-xs text-[#9AA6B8]">{hostList.length} hosts</span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-[#232C3A]">
                  <th className="px-3 py-2 text-left text-[#9AA6B8] uppercase">Hostname</th>
                  <th className="px-3 py-2 text-left text-[#9AA6B8] uppercase">IP</th>
                  <th className="px-3 py-2 text-left text-[#9AA6B8] uppercase">Subnet</th>
                  <th className="px-3 py-2 text-center text-[#9AA6B8] uppercase">Status</th>
                  <th className="px-3 py-2 text-right text-[#9AA6B8] uppercase">CPU</th>
                  <th className="px-3 py-2 text-right text-[#9AA6B8] uppercase">Mem</th>
                </tr>
              </thead>
              <tbody>
                {tableData.slice(0, 10).map((row: any) => (
                  <tr key={row.hostname} className="border-b border-[#161D28]">
                    <td className="px-3 py-2 text-[#E6EAF0] font-mono">{row.hostname}</td>
                    <td className="px-3 py-2 text-[#E6EAF0] font-mono">{row.ipAddress}</td>
                    <td className="px-3 py-2 text-[#E6EAF0] font-mono text-xs">{row.subnetId}</td>
                    <td className="px-3 py-2 text-center"><StatusPill status={row.status as any} size="sm" /></td>
                    <td className="px-3 py-2 text-right text-[#E6EAF0] font-mono text-xs">{row.cpu.toFixed(0)}%</td>
                    <td className="px-3 py-2 text-right text-[#E6EAF0] font-mono text-xs">{row.mem.toFixed(0)}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
};

export default FleetOverview;

